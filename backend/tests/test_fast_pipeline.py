"""Tests for dynamic tree threshold routing, pruning guardrails, 0-LLM tap, and 768px vision."""

from __future__ import annotations

import io

from PIL import Image

from app.engines.tree_gate import (
    RouteLevel,
    extract_direct_tap_target,
    find_unique_direct_tap,
    inspect_and_prune_tree,
)
from app.engines.uitars import compress_vision_frame


def test_pruning_keeps_non_clickable_text_and_routes_level1() -> None:
    nodes = "\n".join(
        f'<node text="元素{i}" clickable="true" bounds="[10,{i * 80}][300,{i * 80 + 60}]" />'
        for i in range(6)
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hierarchy rotation="0">'
        '<node text="" clickable="false" class="android.widget.FrameLayout" '
        'bounds="[0,0][1080,2400]">'
        '<node text="订单总价 ¥99" clickable="false" class="android.widget.TextView" '
        'bounds="[20,20][400,70]" />'
        f"{nodes}"
        "</node></hierarchy>"
    )
    report = inspect_and_prune_tree(xml, 1080, 2400)
    assert report.route == RouteLevel.LEVEL_1_TREE
    # Guardrail #1: non-clickable text MUST be preserved
    labels = [e.label for e in report.elements]
    assert "订单总价 ¥99" in labels
    assert report.meaningful_nodes == 7


def test_dynamic_threshold_routes_sparse_and_canvas_to_ocr_or_vision() -> None:
    # Sparse 3 nodes -> Level 2 OCR augment
    sparse_xml = (
        '<hierarchy><node text="跳过" clickable="true" bounds="[800,80][1000,150]" />'
        '<node text="广告" clickable="false" bounds="[40,80][160,150]" />'
        '<node text="详情" clickable="true" bounds="[400,1800][680,1920]" /></hierarchy>'
    )
    r_sparse = inspect_and_prune_tree(sparse_xml, 1080, 2400)
    assert r_sparse.route == RouteLevel.LEVEL_2_OCR_AUGMENT

    # Opaque game SurfaceView (>80% area) with <6 nodes -> Level 3 Vision immediately
    game_xml = (
        "<hierarchy>"
        '<node text="" class="android.view.SurfaceView" clickable="true" '
        'bounds="[0,0][1080,2350]" />'
        '<node text="v1.2" clickable="false" bounds="[10,10][120,50]" />'
        "</hierarchy>"
    )
    r_game = inspect_and_prune_tree(game_xml, 1080, 2400)
    assert r_game.route == RouteLevel.LEVEL_3_VISION


def test_zero_llm_direct_tap_unique_guardrail() -> None:
    assert extract_direct_tap_target("点击闲鱼") == "闲鱼"
    assert extract_direct_tap_target("打开微信") == "微信"
    # Multi-step instructions must NOT trigger blind single-tap
    assert extract_direct_tap_target("打开微信然后搜索张三") is None

    xml = (
        '<hierarchy>'
        '<node text="闲鱼" clickable="true" bounds="[600,1450][740,1600]" />'
        '<node text="购买" clickable="true" bounds="[800,800][1000,900]" />'
        '<node text="购买" clickable="true" bounds="[800,1200][1000,1300]" />'
        "</hierarchy>"
    )
    report = inspect_and_prune_tree(xml, 1080, 2400)
    hit = find_unique_direct_tap("闲鱼", report.elements)
    assert hit is not None
    assert hit[0] == 670 and hit[1] == 1525

    # Guardrail #2: duplicate "购买" buttons must return None (defer to LLM)
    assert find_unique_direct_tap("购买", report.elements) is None


def test_vision_frame_compression_to_768px_jpeg() -> None:
    img = Image.new("RGBA", (1080, 2400), color=(30, 80, 160, 255))
    raw = io.BytesIO()
    img.save(raw, format="PNG")
    compressed, mime = compress_vision_frame(raw.getvalue(), "image/png", max_side=768)
    assert mime == "image/jpeg"
    with Image.open(io.BytesIO(compressed)) as out_im:
        assert max(out_im.size) == 768
