"""HTML/CSS 3:4 Social Card Renderer & Desktop Tooling Engine (Phase E).

Invariants:
- Generates clean HTML/CSS responsive cards strictly targeting standard 3:4 aspect ratio (1080x1440).
- Outputs are saved directly to account's sandboxed media/ directory.
- No dynamic code execution (exec/eval); 100% deterministic template styling.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.schemas.social_ops import (
    CardRenderRequest,
    CardRenderResult,
    CardRenderTheme,
)
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox

_THEME_STYLES: dict[CardRenderTheme, dict[str, str]] = {
    CardRenderTheme.CLEAN_MINIMAL: {
        "bg_color": "#F8FAFC",
        "card_bg": "#FFFFFF",
        "title_color": "#0F172A",
        "subtitle_color": "#475569",
        "bullet_bg": "#F1F5F9",
        "bullet_color": "#1E293B",
        "accent_color": "#3B82F6",
        "footer_color": "#94A3B8",
        "border": "1px solid #E2E8F0",
    },
    CardRenderTheme.BOLD_CONTRAST: {
        "bg_color": "#FFFBEB",
        "card_bg": "#FEF3C7",
        "title_color": "#78350F",
        "subtitle_color": "#92400E",
        "bullet_bg": "#FDE68A",
        "bullet_color": "#451A03",
        "accent_color": "#D97706",
        "footer_color": "#B45309",
        "border": "2px solid #F59E0B",
    },
    CardRenderTheme.WARM_LIFESTYLE: {
        "bg_color": "#FFF1F2",
        "card_bg": "#FFFFFF",
        "title_color": "#881337",
        "subtitle_color": "#9F1239",
        "bullet_bg": "#FFE4E6",
        "bullet_color": "#4C0519",
        "accent_color": "#E11D48",
        "footer_color": "#FB7185",
        "border": "1px solid #FECDD3",
    },
    CardRenderTheme.TECH_DARK: {
        "bg_color": "#030712",
        "card_bg": "#111827",
        "title_color": "#F9FAFB",
        "subtitle_color": "#9CA3AF",
        "bullet_bg": "#1F2937",
        "bullet_color": "#E5E7EB",
        "accent_color": "#6366F1",
        "footer_color": "#6B7280",
        "border": "1px solid #374151",
    },
}


class SocialCardRenderer:
    """Renders 3:4 aspect ratio cards as standalone HTML files inside account media sandbox."""

    def __init__(self, sandbox: AccountWorkspaceSandbox) -> None:
        self._sandbox = sandbox

    def render_card(self, req: CardRenderRequest) -> CardRenderResult:
        theme_cfg = _THEME_STYLES.get(req.theme, _THEME_STYLES[CardRenderTheme.CLEAN_MINIMAL])
        card_id = str(uuid4())[:10]
        media_dir = self._sandbox.get_dir(req.account_id, "media")

        # Build bullet list HTML
        bullet_html = ""
        for idx, pt in enumerate(req.bullet_points, start=1):
            bullet_html += f"""
            <div class="bullet-item">
                <span class="bullet-badge">{idx}</span>
                <span class="bullet-text">{pt}</span>
            </div>
            """

        subtitle_html = (
            f'<div class="subtitle">{req.subtitle}</div>' if req.subtitle else ""
        )
        footer_html = (
            f'<div class="footer">{req.footer_text}</div>'
            if req.footer_text
            else '<div class="footer">Xore AI Social Ops</div>'
        )

        html_content = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{req.title}</title>
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  body {{
    background-color: {theme_cfg["bg_color"]};
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 100vh;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  }}
  .card-container {{
    width: 540px;
    height: 720px; /* Exact 3:4 aspect ratio (scale to 1080x1440 for print/export) */
    background: {theme_cfg["card_bg"]};
    border-radius: 28px;
    box-shadow: 0 20px 40px rgba(0, 0, 0, 0.08);
    border: {theme_cfg["border"]};
    padding: 44px 38px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    position: relative;
    overflow: hidden;
  }}
  .accent-bar {{
    position: absolute;
    top: 0;
    left: 0;
    right: 0;
    height: 8px;
    background: {theme_cfg["accent_color"]};
  }}
  .header-area {{
    margin-top: 12px;
  }}
  .title {{
    font-size: 32px;
    font-weight: 800;
    color: {theme_cfg["title_color"]};
    line-height: 1.35;
    margin-bottom: 12px;
    letter-spacing: -0.5px;
  }}
  .subtitle {{
    font-size: 16px;
    color: {theme_cfg["subtitle_color"]};
    line-height: 1.5;
  }}
  .content-area {{
    flex: 1;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 16px;
    margin: 24px 0;
  }}
  .bullet-item {{
    background: {theme_cfg["bullet_bg"]};
    border-radius: 16px;
    padding: 16px 20px;
    display: flex;
    align-items: center;
    gap: 14px;
  }}
  .bullet-badge {{
    width: 28px;
    height: 28px;
    background: {theme_cfg["accent_color"]};
    color: #FFFFFF;
    font-size: 14px;
    font-weight: bold;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .bullet-text {{
    font-size: 17px;
    font-weight: 600;
    color: {theme_cfg["bullet_color"]};
    line-height: 1.4;
  }}
  .footer {{
    font-size: 13px;
    font-weight: 500;
    color: {theme_cfg["footer_color"]};
    text-align: center;
    letter-spacing: 0.5px;
    border-top: 1px dashed {theme_cfg["border"]};
    padding-top: 16px;
  }}
</style>
</head>
<body>
  <div class="card-container">
    <div class="accent-bar"></div>
    <div class="header-area">
      <div class="title">{req.title}</div>
      {subtitle_html}
    </div>
    <div class="content-area">
      {bullet_html}
    </div>
    {footer_html}
  </div>
</body>
</html>
"""
        filename = f"card_{card_id}_{req.theme.value}.html"
        full_path = (media_dir / filename).resolve()
        self._sandbox.ensure_safe_path(full_path)
        full_path.write_text(html_content, encoding="utf-8")

        rel_path = f"media/{filename}"

        return CardRenderResult(
            card_id=card_id,
            relative_path=rel_path,
            full_path=str(full_path),
            aspect_ratio=req.aspect_ratio,
            theme=req.theme,
            html_content=html_content,
            created_at=datetime.now(UTC),
        )
