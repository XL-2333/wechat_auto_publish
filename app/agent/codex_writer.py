from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.config import BASE_DIR, settings
from app.schemas import AgentGeneratedArticle


class CodexWriterError(Exception):
    pass


class CodexWriter:
    def __init__(self) -> None:
        self._project_dir = BASE_DIR
        self._schema_path = BASE_DIR / "prompts" / "generated_article.schema.json"
        self._prompt_dir = BASE_DIR / "data" / "prompts" / "agent"
        self._output_dir = BASE_DIR / "data" / "generated" / "agent"

    def generate_article(
        self,
        *,
        topic: str,
        writing_style: str,
        material: dict[str, Any],
    ) -> tuple[AgentGeneratedArticle, Path, Path, Path]:
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        self._prompt_dir.mkdir(parents=True, exist_ok=True)
        self._output_dir.mkdir(parents=True, exist_ok=True)

        prompt_path = self._prompt_dir / f"{run_id}.md"
        output_path = self._output_dir / f"{run_id}.json"
        raw_output_path = self._output_dir / f"{run_id}.raw.txt"
        prompt = self._build_prompt(topic=topic, writing_style=writing_style, material=material)
        prompt_path.write_text(prompt, encoding="utf-8")

        args = [
            settings.codex_cli_path,
            "exec",
            "--cd",
            str(self._project_dir),
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--ask-for-approval",
            "never",
            "--color",
            "never",
            "--output-schema",
            str(self._schema_path),
            "-o",
            str(raw_output_path),
            "-",
        ]
        if settings.codex_model:
            args[2:2] = ["--model", settings.codex_model]

        try:
            completed = subprocess.run(
                args,
                input=prompt,
                text=True,
                capture_output=True,
                timeout=settings.codex_timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise CodexWriterError(f"codex executable not found: {settings.codex_cli_path}") from exc
        except subprocess.TimeoutExpired as exc:
            raise CodexWriterError("codex generation timed out") from exc

        if completed.returncode != 0:
            stderr = _trim(completed.stderr)
            stdout = _trim(completed.stdout)
            raise CodexWriterError(f"codex generation failed: stderr={stderr}; stdout={stdout}")

        raw_text = raw_output_path.read_text(encoding="utf-8").strip() if raw_output_path.exists() else ""
        if not raw_text:
            raw_text = completed.stdout.strip()
            raw_output_path.write_text(raw_text, encoding="utf-8")

        data = _parse_json_object(raw_text)
        try:
            generated = AgentGeneratedArticle.model_validate(data)
        except ValidationError as exc:
            raise CodexWriterError(f"codex output validation failed: {exc}") from exc

        output_path.write_text(
            json.dumps(generated.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return generated, prompt_path, output_path, raw_output_path

    @staticmethod
    def _build_prompt(*, topic: str, writing_style: str, material: dict[str, Any]) -> str:
        material_json = json.dumps(material, ensure_ascii=False, indent=2)
        return f"""
你是微信公众号文章创作 Agent，只负责根据素材生成一篇公众号文章。

硬性要求：
- 只输出一个 JSON 对象，不要 Markdown 代码块，不要解释说明。
- JSON 必须符合调用方提供的 JSON Schema。
- content 必须是可直接用于微信公众号草稿的 HTML 片段。
- 不要调用任何工具，不要修改文件，不要读取密钥，不要连接微信接口，不要发布文章。
- 不要编造具体数字；素材没有的数据可以做定性分析，但不能冒充事实。
- 不要出现“我是 AI”“作为语言模型”“无法访问”等表述。

文章主题：
{topic}

写作风格：
{writing_style}

素材 JSON：
{material_json}

输出字段说明：
- title: 公众号文章标题，128 字以内。
- author: 作者名，建议使用“Codex Agent”或贴合主题的编辑名。
- digest: 文章摘要，适合公众号摘要。
- content: HTML 正文，使用 h2、p、ul、li 等标签。
- content_format: 固定为 "html"。
- cover_title: 用于封面图的大标题，尽量短。
- cover_subtitle: 用于封面图的副标题。
- cover_prompt: 封面视觉建议，后续可接图片生成模型。
- source_summary: 简要说明使用了哪些素材。
- risk_notes: 如有事实风险、合规风险或需要人工核查的点，写入数组；没有则输出空数组。
""".strip()


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                data, _ = decoder.raw_decode(text[index:])
                break
            except json.JSONDecodeError:
                continue
        else:
            raise CodexWriterError("codex output did not contain a JSON object")

    if not isinstance(data, dict):
        raise CodexWriterError("codex output must be a JSON object")
    return data


def _trim(value: str, limit: int = 2000) -> str:
    value = (value or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit] + "...[truncated]"

