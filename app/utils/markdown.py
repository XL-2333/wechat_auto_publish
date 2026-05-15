from __future__ import annotations

from html import escape


def render_content(content: str, content_format: str) -> str:
    if content_format == "markdown":
        try:
            import markdown
        except ImportError:
            return f"<p>{escape(content)}</p>"
        return markdown.markdown(
            content,
            extensions=["extra", "sane_lists", "tables"],
            output_format="html5",
        )
    return content
