"""Fallback UI wireframe PNG synthesizer from `uiautomator dump` for FLAG_SECURE screens."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_FONT_CANDIDATES = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/arial.ttf",
)


def _load_font(size: int = 24):  # type: ignore[no-untyped-def]
    from PIL import ImageFont

    for fp in _FONT_CANDIDATES:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def synthesize_wireframe_from_xml(
    xml_text: str,
    width: int = 1080,
    height: int = 2400,
) -> tuple[bytes | None, list[str]]:
    """Render an Android UI hierarchy XML into a 1:1 PNG wireframe + element coordinate summary."""
    idx = xml_text.find("<?xml")
    if idx == -1:
        idx = xml_text.find("<hierarchy")
    if idx == -1:
        return None, []

    clean_xml = xml_text[idx:].strip()
    try:
        root = ET.fromstring(clean_xml)
    except ET.ParseError:
        return None, []

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None, []

    img = Image.new("RGB", (width, height), color=(18, 23, 35))
    draw = ImageDraw.Draw(img)
    font_sm = _load_font(22)
    font_md = _load_font(26)

    # Header banner indicating FLAG_SECURE structural view
    draw.rectangle([0, 0, width, 64], fill=(30, 41, 59))
    draw.text(
        (24, 16),
        "FLAG_SECURE 隐私保护页 · 无障碍控件实时布局",
        fill=(148, 163, 184),
        font=font_sm,
    )

    summary_lines: list[str] = []
    for node in root.iter("node"):
        bounds_str = node.attrib.get("bounds", "")
        m = _BOUNDS_RE.match(bounds_str)
        if not m:
            continue
        x1, y1, x2, y2 = (int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))
        if x2 <= x1 or y2 <= y1:
            continue
        box_w = x2 - x1
        box_h = y2 - y1
        # Skip full-screen background containers unless labeled
        text = (node.attrib.get("text") or "").strip()
        desc = (node.attrib.get("content-desc") or "").strip()
        res_id = (node.attrib.get("resource-id") or "").strip().split("/")[-1]
        clickable = node.attrib.get("clickable") == "true"
        editable = "EditText" in (node.attrib.get("class") or "")

        label = text or desc or (res_id if clickable or editable else "")
        if not label and not clickable and not editable:
            if box_w < width * 0.95 and box_h < height * 0.9:
                draw.rectangle([x1, y1, x2, y2], outline=(45, 55, 72), width=1)
            continue

        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2

        if editable:
            fill_col = (30, 41, 59)
            border_col = (56, 189, 248)
        elif clickable:
            fill_col = (30, 58, 138)
            border_col = (96, 165, 250)
        else:
            fill_col = (24, 32, 48)
            border_col = (71, 85, 105)

        draw.rectangle([x1, y1, x2, y2], fill=fill_col, outline=border_col, width=3)
        if label:
            clipped = label[:28]
            tx = max(x1 + 10, min(cx - len(clipped) * 11, x2 - 24))
            ty = max(y1 + 6, cy - 14)
            draw.text((tx, ty), clipped, fill=(241, 245, 249), font=font_md)

        if (clickable or editable or text or desc) and len(summary_lines) < 45:
            kind = "输入框" if editable else ("按钮" if clickable else "文本")
            display_label = label or "未命名控件"
            summary_lines.append(
                f"- [{kind}] \"{display_label}\" center=({cx}, {cy}) bounds=[{x1},{y1},{x2},{y2}]"
            )

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue(), summary_lines
