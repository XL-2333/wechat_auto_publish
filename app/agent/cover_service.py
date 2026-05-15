from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path

from app.config import BASE_DIR


class CoverGenerationError(Exception):
    pass


class CoverService:
    def __init__(self) -> None:
        self._output_dir = BASE_DIR / "uploads" / "covers" / "agent"

    def generate_cover(self, *, title: str, subtitle: str, topic: str) -> Path:
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError as exc:
            raise CoverGenerationError("Pillow is required to generate cover images") from exc

        self._output_dir.mkdir(parents=True, exist_ok=True)
        width, height = 900, 500
        palette = _palette_for(topic)
        image = Image.new("RGB", (width, height), palette["background"])
        draw = ImageDraw.Draw(image)

        draw.rectangle((0, 0, width, 88), fill=palette["top"])
        draw.rectangle((0, 88, width, height), fill=palette["background"])
        draw.rectangle((56, 120, 66, 390), fill=palette["accent"])
        draw.ellipse((690, 80, 1030, 420), fill=palette["soft"])
        draw.rectangle((650, 360, 860, 372), fill=palette["accent"])

        title_font = _load_font(54)
        subtitle_font = _load_font(27)
        meta_font = _load_font(22)

        draw.text((58, 29), "WECHAT AUTO PUBLISH", font=meta_font, fill=palette["top_text"])
        draw.text((56, 412), datetime.now().strftime("%Y-%m-%d"), font=meta_font, fill=palette["muted"])

        y = 140
        for line in _wrap_text(draw, title, title_font, 650, max_lines=3):
            draw.text((92, y), line, font=title_font, fill=palette["text"])
            y += 68

        y += 16
        for line in _wrap_text(draw, subtitle, subtitle_font, 650, max_lines=2):
            draw.text((94, y), line, font=subtitle_font, fill=palette["muted"])
            y += 38

        digest = hashlib.sha1(f"{title}{subtitle}{datetime.now().isoformat()}".encode("utf-8")).hexdigest()[:10]
        path = self._output_dir / f"agent-cover-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{digest}.jpg"
        image.save(path, format="JPEG", quality=92, optimize=True)
        return path


def _load_font(size: int):
    from PIL import ImageFont

    candidates = [
        # Linux
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        # Windows
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
        "C:/Windows/Fonts/Deng.ttf",
        # macOS
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/Library/Fonts/Songti.ttc",
    ]
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(draw, text: str, font, max_width: int, *, max_lines: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for char in text.strip():
        candidate = current + char
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = char
        if len(lines) >= max_lines:
            break
    if current and len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines and len("".join(lines)) < len(text.strip()):
        last = lines[-1]
        lines[-1] = last[:-1] + "..." if len(last) > 1 else "..."
    return lines or [text[:20]]


def _palette_for(seed: str) -> dict[str, tuple[int, int, int]]:
    palettes = [
        {
            "background": (246, 244, 238),
            "top": (31, 58, 95),
            "top_text": (246, 244, 238),
            "text": (29, 35, 42),
            "muted": (83, 96, 111),
            "accent": (0, 132, 119),
            "soft": (224, 235, 230),
        },
        {
            "background": (244, 246, 249),
            "top": (43, 49, 57),
            "top_text": (248, 248, 248),
            "text": (28, 33, 39),
            "muted": (95, 84, 76),
            "accent": (189, 77, 64),
            "soft": (232, 225, 213),
        },
        {
            "background": (241, 246, 244),
            "top": (37, 72, 73),
            "top_text": (248, 249, 246),
            "text": (30, 37, 35),
            "muted": (83, 102, 100),
            "accent": (204, 142, 72),
            "soft": (227, 235, 232),
        },
    ]
    index = int(hashlib.sha1(seed.encode("utf-8")).hexdigest(), 16) % len(palettes)
    return palettes[index]

