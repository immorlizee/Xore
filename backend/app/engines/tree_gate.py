"""Accessibility-tree pruning, pre-pruning dynamic threshold gate, and zero-LLM unique text tap."""

from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from enum import StrEnum

from app.services.ocr_service import OCRItem

_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")
_OPAQUE_CANVAS_CLASSES = (
    "SurfaceView",
    "GLSurfaceView",
    "TextureView",
    "UnityPlayer",
    "FlutterView",
    "FlutterSurfaceView",
    "Cocos2dxGLSurfaceView",
)

# Single-step explicit tap instruction pattern (excludes multi-step connectors)
_DIRECT_TAP_RE = re.compile(
    r"^(?:请|帮我)?(?:点击|点一下|点开|打开|轻触|选择|tap|click)\s*[\"'“‘「【]?(?P<target>[^\"'”’」】\s，,。；;]{1,20})[\"'”’」】]?$",
    re.IGNORECASE,
)
_COMPOUND_CONNECTORS = ("然后", "并且", "之后", "再", "并输入", "搜索", "输入", "滑动", "返回")


class RouteLevel(StrEnum):
    LEVEL_1_TREE = "level1_tree"
    LEVEL_2_OCR_AUGMENT = "level2_ocr_augment"
    LEVEL_3_VISION = "level3_vision"


@dataclass(frozen=True)
class PrunedElement:
    index: int
    kind: str  # "按钮" | "输入框" | "勾选框" | "文本"
    label: str
    center_x: int
    center_y: int
    bounds: tuple[int, int, int, int]
    clickable: bool
    editable: bool
    checked: bool
    focused: bool


@dataclass(frozen=True)
class TreeHealthReport:
    total_nodes: int
    meaningful_nodes: int
    opaque_canvas_ratio: float
    route: RouteLevel
    reason: str
    fingerprint: str
    elements: list[PrunedElement]

    def format_compact_prompt(self, max_elements: int = 60) -> str:
        """Render pruned elements into ultra-compact lines (~200-400 tokens)."""
        lines: list[str] = []
        for el in self.elements[:max_elements]:
            flags: list[str] = []
            if el.checked:
                flags.append("已勾选")
            if el.focused:
                flags.append("已聚焦")
            flag_str = f" [{'/'.join(flags)}]" if flags else ""
            safe_label = el.label.replace("\n", " ").strip()[:40]
            lines.append(
                f"[{el.index}] {el.kind} \"{safe_label}\" ({el.center_x},{el.center_y}){flag_str}"
            )
        return "\n".join(lines)


def inspect_and_prune_tree(
    xml_text: str | None,
    screen_width: int = 1080,
    screen_height: int = 2400,
    healthy_min_nodes: int = 6,
    sparse_min_nodes: int = 2,
    opaque_ratio_threshold: float = 0.80,
) -> TreeHealthReport:
    """Evaluate pre-pruning tree metrics, decide route level, and safely prune empty containers.

    Safety guardrail #1: Every node carrying visible `text` or `content-desc` is ALWAYS kept
    (even when `clickable=false`) so page titles, prices, and dialog messages are never lost.
    """
    if not xml_text:
        return TreeHealthReport(
            total_nodes=0,
            meaningful_nodes=0,
            opaque_canvas_ratio=0.0,
            route=RouteLevel.LEVEL_3_VISION,
            reason="无障碍树为空，主动切换视觉引擎兜底",
            fingerprint="empty",
            elements=[],
        )

    idx = xml_text.find("<?xml")
    if idx == -1:
        idx = xml_text.find("<hierarchy")
    if idx == -1:
        return TreeHealthReport(
            total_nodes=0,
            meaningful_nodes=0,
            opaque_canvas_ratio=0.0,
            route=RouteLevel.LEVEL_3_VISION,
            reason="无障碍树格式无效，主动切换视觉引擎兜底",
            fingerprint="invalid",
            elements=[],
        )

    try:
        root = ET.fromstring(xml_text[idx:].strip())
    except ET.ParseError:
        return TreeHealthReport(
            total_nodes=0,
            meaningful_nodes=0,
            opaque_canvas_ratio=0.0,
            route=RouteLevel.LEVEL_3_VISION,
            reason="无障碍树 XML 解析失败，主动切换视觉引擎兜底",
            fingerprint="parse_error",
            elements=[],
        )

    screen_area = max(1, screen_width * screen_height)
    total_nodes = 0
    max_opaque_area = 0
    elements: list[PrunedElement] = []
    seen_dedup: set[tuple[str, int, int, str]] = set()
    fp_tokens: list[str] = []

    for node in root.iter("node"):
        total_nodes += 1
        bounds_str = node.attrib.get("bounds", "")
        m = _BOUNDS_RE.match(bounds_str)
        if not m:
            continue
        x1, y1, x2, y2 = (int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))
        if x2 <= x1 or y2 <= y1:
            continue
        # Ignore completely off-screen nodes
        if x2 <= 0 or y2 <= 0 or x1 >= screen_width or y1 >= screen_height:
            continue

        cls_name = node.attrib.get("class") or ""
        area = (x2 - x1) * (y2 - y1)
        child_count = len(list(node))
        if any(tag in cls_name for tag in _OPAQUE_CANVAS_CLASSES) or (
            "WebView" in cls_name and child_count == 0
        ):
            max_opaque_area = max(max_opaque_area, area)

        text = (node.attrib.get("text") or "").strip()
        desc = (node.attrib.get("content-desc") or "").strip()
        res_id = (node.attrib.get("resource-id") or "").strip().split("/")[-1]
        clickable = node.attrib.get("clickable") == "true"
        checkable = node.attrib.get("checkable") == "true"
        checked = node.attrib.get("checked") == "true"
        focused = node.attrib.get("focused") == "true"
        editable = "EditText" in cls_name

        # Guardrail #1: keep ALL text/desc nodes + actionable controls; drop empty layout shells
        has_text = bool(text or desc)
        if not has_text and not clickable and not editable and not checkable:
            continue
        # Skip unlabeled full-screen clickable backdrop containers
        if not has_text and not editable and area > screen_area * 0.85:
            continue

        label = text or desc or res_id or ("输入框" if editable else "未命名按钮")
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2

        if editable:
            kind = "输入框"
        elif checkable:
            kind = "勾选框"
        elif clickable:
            kind = "按钮"
        else:
            kind = "文本"

        dedup_key = (label, cx // 8, cy // 8, kind)
        if dedup_key in seen_dedup:
            continue
        seen_dedup.add(dedup_key)

        el = PrunedElement(
            index=len(elements) + 1,
            kind=kind,
            label=label,
            center_x=cx,
            center_y=cy,
            bounds=(x1, y1, x2, y2),
            clickable=clickable,
            editable=editable,
            checked=checked,
            focused=focused,
        )
        elements.append(el)
        fp_tokens.append(f"{kind}:{label}:{cx // 16}:{cy // 16}")

    meaningful_count = len(elements)
    opaque_ratio = round(min(1.0, max_opaque_area / screen_area), 3)
    digest = hashlib.md5("|".join(fp_tokens[:50]).encode("utf-8")).hexdigest()[:12]

    # Dynamic pre-pruning threshold routing
    if meaningful_count < sparse_min_nodes:
        route = RouteLevel.LEVEL_3_VISION
        reason = (
            f"有效节点数 ({meaningful_count}) 低于视觉阈值 ({sparse_min_nodes})，"
            "主动切换视觉兜底"
        )
    elif opaque_ratio > opaque_ratio_threshold and meaningful_count < healthy_min_nodes:
        route = RouteLevel.LEVEL_3_VISION
        reason = (
            f"检测到高占比自绘画布 ({int(opaque_ratio * 100)}%) 且节点稀疏 ({meaningful_count})，"
            "主动切换视觉兜底"
        )
    elif meaningful_count < healthy_min_nodes:
        route = RouteLevel.LEVEL_2_OCR_AUGMENT
        reason = (
            f"有效节点较少 ({meaningful_count} < {healthy_min_nodes})，"
            "启用视频流 RapidOCR 补全文字坐标"
        )
    else:
        route = RouteLevel.LEVEL_1_TREE
        reason = f"无障碍树健康 ({meaningful_count} 个有效元素，已从 {total_nodes} 个原始节点剪枝)"

    return TreeHealthReport(
        total_nodes=total_nodes,
        meaningful_nodes=meaningful_count,
        opaque_canvas_ratio=opaque_ratio,
        route=route,
        reason=reason,
        fingerprint=digest,
        elements=elements,
    )


def extract_direct_tap_target(instruction: str) -> str | None:
    """Extract target label if and only if the instruction is an unambiguous single-step tap."""
    clean = instruction.strip()
    if not clean or any(conn in clean for conn in _COMPOUND_CONNECTORS):
        return None
    m = _DIRECT_TAP_RE.match(clean)
    if not m:
        return None
    target = m.group("target").strip()
    return target if target else None


def find_unique_direct_tap(
    target: str,
    elements: list[PrunedElement],
    ocr_items: list[OCRItem] | None = None,
) -> tuple[int, int, str] | None:
    """Guardrail #2: Return `(x, y, source_desc)` ONLY when `target` has a unique match (count==1).

    Searches accessibility tree first (exact match -> substring match), then RapidOCR if provided.
    Returns `None` on 0 matches OR >=2 ambiguous matches so LLM can disambiguate safely.
    """
    norm_target = target.strip().lower()
    if not norm_target:
        return None

    # 1. Exact case-insensitive match in accessibility tree
    exact_tree = [el for el in elements if el.label.strip().lower() == norm_target]
    if len(exact_tree) == 1:
        hit = exact_tree[0]
        return hit.center_x, hit.center_y, f"无障碍树精确唯一命中「{hit.label}」"
    if len(exact_tree) > 1:
        return None

    # 2. Substring match in accessibility tree (only if unique across screen)
    sub_tree = [el for el in elements if norm_target in el.label.strip().lower()]
    if len(sub_tree) == 1:
        hit = sub_tree[0]
        return hit.center_x, hit.center_y, f"无障碍树唯一包含命中「{hit.label}」"
    if len(sub_tree) > 1:
        return None

    # 3. Fallback to RapidOCR items if provided
    if ocr_items:
        exact_ocr = [
            it
            for it in ocr_items
            if it.text.strip().lower() == norm_target and it.confidence >= 0.7
        ]
        if len(exact_ocr) == 1:
            hit_o = exact_ocr[0]
            return hit_o.center_x, hit_o.center_y, f"RapidOCR 精确唯一命中「{hit_o.text}」"
        if len(exact_ocr) > 1:
            return None

        sub_ocr = [
            it
            for it in ocr_items
            if norm_target in it.text.strip().lower() and it.confidence >= 0.75
        ]
        if len(sub_ocr) == 1:
            hit_o = sub_ocr[0]
            return hit_o.center_x, hit_o.center_y, f"RapidOCR 唯一包含命中「{hit_o.text}」"

    return None
