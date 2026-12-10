"""Low-token FastTreePlannerEngine: 0-LLM tap, memory replay, pruned tree + OCR + DeepSeek."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx

from app.api.ws import get_latest_stream_frame_jpeg
from app.devices.adb import ADBManager
from app.devices.transport import TransportManager
from app.engines.base import ControlEngine
from app.engines.mobilerun import _detect_llm_env
from app.engines.tree_gate import (
    PrunedElement,
    RouteLevel,
    extract_direct_tap_target,
    find_unique_direct_tap,
    inspect_and_prune_tree,
)
from app.schemas.action import ActionEvent, ActionType, Bounds, Point, TaskRequest
from app.services.memory_store import (
    ActionMemoryStore,
    normalize_instruction,
    parse_exact_replay_steps,
)
from app.services.ocr_service import OCRItem, OCRService

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)

_FAST_SYSTEM_PROMPT = (
    "你是极速 Android 操控规划器。根据当前元素列表与任务目标，"
    "每次仅输出一行合法 JSON，不要额外解释。\n"
    "支持动作格式：\n"
    '1. 点击: {"thought":"简述","action":"click","x":540,"y":1200,'
    '"fact":"可选:跨页需记住的关键信息"}\n'
    '2. 长按: {"thought":"简述","action":"long_press","x":540,"y":1200}\n'
    '3. 滑动: {"thought":"简述","action":"swipe","x1":540,"y1":1800,"x2":540,"y2":600}\n'
    '4. 输入: {"thought":"简述","action":"input","text":"内容"}\n'
    "5. 点击输入框并输入(确定性合并): "
    '{"thought":"简述","action":"tap_and_input","x":540,"y":180,"text":"关键词","press_enter":true}\n'
    '6. 系统键: {"thought":"简述","action":"keyevent","keycode":"BACK"} '
    "(BACK/HOME/ENTER)\n"
    '7. 等待: {"thought":"简述","action":"wait"}\n'
    '8. 完成: {"thought":"简述结果","action":"done"}\n'
    "注意：仅在点击输入框并输入文字时使用 tap_and_input；触发页面跳转的点击必须单独输出 click。"
)


def _extract_json_dict(raw_text: str) -> dict[str, Any] | None:
    m = _JSON_BLOCK_RE.search(raw_text.strip())
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _find_element_bounds(
    elements: list[PrunedElement], x: int, y: int
) -> Bounds | None:
    for el in elements:
        x1, y1, x2, y2 = el.bounds
        if x1 <= x <= x2 and y1 <= y <= y2:
            return Bounds(x1=x1, y1=y1, x2=x2, y2=y2)
    return None


class FastTreePlannerEngine(ControlEngine):
    """High-speed, low-token primary engine with dynamic threshold escalation to Vision."""

    name = "fast_tree"

    def __init__(
        self,
        adb: ADBManager | None = None,
        transport: TransportManager | None = None,
        memory_store: ActionMemoryStore | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._adb = adb or ADBManager()
        self._transport = transport
        self._memory_store = memory_store
        self._external_client = http_client
        self._stopped_tasks: set[str] = set()
        self._pending_hints: dict[str, list[str]] = {}

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        llm_cfg = _detect_llm_env()
        if not llm_cfg["provider"] or not llm_cfg["api_base"]:
            return False, "未配置主推理 AI 模型接口或 API Key。"
        return True, f"极速剪枝规划引擎已就绪 ({llm_cfg['model']})"

    async def stop_task(self, task_id: str) -> bool:
        self._stopped_tasks.add(task_id)
        self._pending_hints.pop(task_id, None)
        return True

    async def send_hint(self, task_id: str, hint: str) -> bool:
        clean = hint.strip()
        if not clean:
            return False
        self._pending_hints.setdefault(task_id, []).append(clean)
        return True

    async def _capture_fast_ocr(self, serial: str) -> list[OCRItem]:
        """Grab frame from live H.264 stream (~50ms) first, then run singleton RapidOCR."""
        frame = await asyncio.to_thread(get_latest_stream_frame_jpeg, serial)
        if not frame:
            if self._transport is not None:
                frame, _ = await asyncio.to_thread(self._transport.capture_frame, serial)
            else:
                frame = await asyncio.to_thread(self._adb.capture_screenshot_png, serial)
        if not frame:
            return []
        try:
            items, _ = await asyncio.to_thread(OCRService.instance().recognize_bytes, frame)
            return items
        except Exception:
            return []

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        self._pending_hints.pop(task_id, None)
        serial = request.device_serial
        actor: Any = self._transport if self._transport is not None else self._adb
        step = 0

        if self._transport is not None:
            width, height = await asyncio.to_thread(self._transport.get_resolution, serial)
        else:
            width, height = await asyncio.to_thread(self._adb.get_screen_size, serial)

        # --- Layer 0: Zero-LLM Unique Text Direct Tap (0 Tokens) ---
        direct_target = extract_direct_tap_target(request.instruction)
        initial_xml = await asyncio.to_thread(self._adb.dump_ui_hierarchy_xml, serial)
        initial_report = inspect_and_prune_tree(initial_xml, width, height)

        if direct_target:
            hit = find_unique_direct_tap(direct_target, initial_report.elements)
            if hit is None:
                ocr_items = await self._capture_fast_ocr(serial)
                hit = find_unique_direct_tap(direct_target, initial_report.elements, ocr_items)
            if hit is not None:
                hx, hy, src_desc = hit
                await asyncio.to_thread(actor.tap, serial, hx, hy)
                step += 1
                yield ActionEvent(
                    task_id=task_id,
                    device_serial=serial,
                    step=step,
                    action_type=ActionType.CLICK,
                    description=f"[零Token直击] {src_desc} ({hx},{hy})",
                    point=Point(x=hx, y=hy),
                    bounds=_find_element_bounds(initial_report.elements, hx, hy),
                    timestamp=datetime.now(UTC),
                )
                step += 1
                yield ActionEvent(
                    task_id=task_id,
                    device_serial=serial,
                    step=step,
                    action_type=ActionType.DONE,
                    description=f"[零Token直击] 已完成：{request.instruction}",
                    timestamp=datetime.now(UTC),
                )
                return

        # --- Layer 0.5: Action Memory Deterministic Replay with Anchor Guardrail (0 Tokens) ---
        if request.use_memory and self._memory_store is not None:
            fg_pkg = await asyncio.to_thread(self._adb.get_foreground_package, serial) or "global"
            candidates = await asyncio.to_thread(
                self._memory_store.search_relevant, request.instruction, fg_pkg, 1
            )
            if candidates:
                top = candidates[0]
                exact_match = normalize_instruction(top.instruction) == normalize_instruction(
                    request.instruction
                )
                if exact_match and top.app_package == fg_pkg:
                    replay_steps = parse_exact_replay_steps(top)
                    if replay_steps:
                        replayed_all = True
                        cur_report = initial_report
                        for r_idx, r_step in enumerate(replay_steps):
                            if task_id in self._stopped_tasks:
                                return
                            cur_pkg = (
                                await asyncio.to_thread(self._adb.get_foreground_package, serial)
                                or "global"
                            )
                            if r_idx == 0 and cur_pkg != fg_pkg:
                                replayed_all = False
                                break
                            anchor = r_step.get("anchor")
                            tx = int(r_step.get("x", 0))
                            ty = int(r_step.get("y", 0))
                            if isinstance(anchor, str) and anchor:
                                anchor_hit = find_unique_direct_tap(anchor, cur_report.elements)
                                if anchor_hit is None:
                                    # Anchor missing (e.g. popup interrupted) -> hand back to AI!
                                    replayed_all = False
                                    break
                                tx, ty, _ = anchor_hit

                            kind = r_step["kind"]
                            step += 1
                            if kind == "click":
                                await asyncio.to_thread(actor.tap, serial, tx, ty)
                                yield ActionEvent(
                                    task_id=task_id,
                                    device_serial=serial,
                                    step=step,
                                    action_type=ActionType.CLICK,
                                    description=f"[记忆回放] {r_step['desc']}",
                                    point=Point(x=tx, y=ty),
                                    timestamp=datetime.now(UTC),
                                )
                            elif kind == "swipe":
                                x1, y1 = int(r_step["x1"]), int(r_step["y1"])
                                x2, y2 = int(r_step["x2"]), int(r_step["y2"])
                                await asyncio.to_thread(actor.swipe, serial, x1, y1, x2, y2, 300)
                                yield ActionEvent(
                                    task_id=task_id,
                                    device_serial=serial,
                                    step=step,
                                    action_type=ActionType.SWIPE,
                                    description=f"[记忆回放] {r_step['desc']}",
                                    point=Point(x=x1, y=y1),
                                    end_point=Point(x=x2, y=y2),
                                    timestamp=datetime.now(UTC),
                                )
                            await asyncio.sleep(0.35)
                            if r_idx + 1 < len(replay_steps):
                                nxt_xml = await asyncio.to_thread(
                                    self._adb.dump_ui_hierarchy_xml, serial
                                )
                                cur_report = inspect_and_prune_tree(nxt_xml, width, height)

                        if replayed_all:
                            step += 1
                            yield ActionEvent(
                                task_id=task_id,
                                device_serial=serial,
                                step=step,
                                action_type=ActionType.DONE,
                                description=f"[记忆回放] 零 Token 完成：{request.instruction}",
                                timestamp=datetime.now(UTC),
                            )
                            return

        # --- Layer 1 & 2: Dynamic Threshold Gate + Pruned Tree + Video-Stream OCR + DeepSeek ---
        llm_cfg = _detect_llm_env()
        if not llm_cfg["provider"] or not llm_cfg["api_base"]:
            yield ActionEvent(
                task_id=task_id,
                device_serial=serial,
                step=step + 1,
                action_type=ActionType.ERROR,
                description="主推理 AI 未配置 Base URL 或 API Key，切换兜底引擎",
                timestamp=datetime.now(UTC),
            )
            return

        api_base = (llm_cfg["api_base"] or "").rstrip("/")
        api_key = llm_cfg["api_key"] or "EMPTY"
        model = llm_cfg["model"] or "deepseek-chat"
        effective_goal = request.prompt_override or request.instruction

        # Guardrail #3: Sliding window (last 4 steps only) + persistent extracted_facts slot
        recent_steps: list[str] = []
        extracted_facts: list[str] = []
        last_fingerprint = ""
        stagnant_steps = 0

        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(timeout=35.0)

        try:
            for loop_idx in range(request.max_steps):
                if task_id in self._stopped_tasks:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step + 1,
                        action_type=ActionType.DONE,
                        description="收到急停指令，已终止任务。",
                        timestamp=datetime.now(UTC),
                    )
                    return

                if loop_idx == 0:
                    report = initial_report
                else:
                    xml = await asyncio.to_thread(self._adb.dump_ui_hierarchy_xml, serial)
                    report = inspect_and_prune_tree(xml, width, height)

                if report.fingerprint == last_fingerprint and loop_idx > 0:
                    stagnant_steps += 1
                else:
                    stagnant_steps = 0
                last_fingerprint = report.fingerprint

                # Dynamic threshold escalation to Level 3 Vision
                if report.route == RouteLevel.LEVEL_3_VISION:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step + 1,
                        action_type=ActionType.ERROR,
                        description=f"[动态阈值触发] {report.reason}",
                        timestamp=datetime.now(UTC),
                    )
                    return

                if stagnant_steps >= 2:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step + 1,
                        action_type=ActionType.ERROR,
                        description="连续 2 步无障碍树无变化，主动升级至视觉兜底引擎",
                        timestamp=datetime.now(UTC),
                    )
                    return

                # Level 2: Sparse tree -> augment with 50ms video-stream RapidOCR
                ocr_block = ""
                if report.route == RouteLevel.LEVEL_2_OCR_AUGMENT:
                    ocr_items = await self._capture_fast_ocr(serial)
                    if ocr_items:
                        ocr_lines = [
                            f"[OCR-{i + 1}] \"{it.text}\" ({it.center_x},{it.center_y})"
                            for i, it in enumerate(ocr_items[:35])
                            if it.confidence >= 0.7
                        ]
                        if ocr_lines:
                            ocr_block = "\n[RapidOCR 视觉补充文字]:\n" + "\n".join(ocr_lines)

                for h in self._pending_hints.pop(task_id, []):
                    extracted_facts.append(f"人工提示:{h}")

                facts_str = (
                    f"\n[关键事实记忆]: {' | '.join(extracted_facts[-6:])}"
                    if extracted_facts
                    else ""
                )
                history_str = (
                    "\n[最近4步]:\n" + "\n".join(recent_steps[-4:]) if recent_steps else ""
                )
                elements_str = report.format_compact_prompt(max_elements=60)

                user_prompt = (
                    f"目标: {effective_goal}\n"
                    f"分辨率: {width}x{height}{facts_str}{history_str}\n"
                    f"[当前界面元素 ({report.meaningful_nodes}/{report.total_nodes})]:\n"
                    f"{elements_str}{ocr_block}"
                )

                try:
                    resp = await client.post(
                        f"{api_base}/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": model,
                            "temperature": 0.0,
                            "max_tokens": 220,
                            "messages": [
                                {"role": "system", "content": _FAST_SYSTEM_PROMPT},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    resp.raise_for_status()
                    raw_reply = str(resp.json()["choices"][0]["message"]["content"])
                except Exception as exc:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step + 1,
                        action_type=ActionType.ERROR,
                        description=f"主推理请求异常: {exc}",
                        timestamp=datetime.now(UTC),
                    )
                    return

                plan = _extract_json_dict(raw_reply)
                if not plan:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step + 1,
                        action_type=ActionType.ERROR,
                        description=f"主推理未返回有效动作 JSON: {raw_reply[:80]}",
                        timestamp=datetime.now(UTC),
                    )
                    return

                act = str(plan.get("action", "")).lower().strip()
                thought = str(plan.get("thought", "")).strip()
                new_fact = plan.get("fact")
                if isinstance(new_fact, str) and new_fact.strip():
                    clean_fact = new_fact.strip()
                    if clean_fact not in extracted_facts:
                        extracted_facts.append(clean_fact)

                step += 1
                if act == "done":
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.DONE,
                        description=f"[极速规划] 任务完成：{thought or '已达成目标'}",
                        timestamp=datetime.now(UTC),
                    )
                    return

                if act == "click":
                    x, y = int(plan.get("x", width // 2)), int(plan.get("y", height // 2))
                    await asyncio.to_thread(actor.tap, serial, x, y)
                    recent_steps.append(f"Step{step}: click({x},{y}) {thought[:40]}")
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.CLICK,
                        description=f"[极速规划] {thought or '点击控件'}",
                        point=Point(x=x, y=y),
                        bounds=_find_element_bounds(report.elements, x, y),
                        timestamp=datetime.now(UTC),
                    )
                elif act == "tap_and_input":
                    # Guardrail #4: Deterministic multi-action batching (focus + input + enter)
                    x, y = int(plan.get("x", width // 2)), int(plan.get("y", height // 2))
                    txt = str(plan.get("text", ""))
                    press_enter = bool(plan.get("press_enter", False))
                    await asyncio.to_thread(actor.tap, serial, x, y)
                    await asyncio.sleep(0.25)
                    if txt:
                        await asyncio.to_thread(actor.input_text, serial, txt)
                    if press_enter:
                        await asyncio.sleep(0.15)
                        await asyncio.to_thread(actor.keyevent, serial, 66)
                    recent_steps.append(
                        f"Step{step}: tap_and_input({x},{y},'{txt[:16]}',enter={press_enter})"
                    )
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.INPUT,
                        description=f"[合并执行] {thought or f'点击输入框并输入 {txt}'}",
                        point=Point(x=x, y=y),
                        text=txt,
                        timestamp=datetime.now(UTC),
                    )
                elif act == "long_press":
                    x, y = int(plan.get("x", width // 2)), int(plan.get("y", height // 2))
                    await asyncio.to_thread(actor.swipe, serial, x, y, x, y, 800)
                    recent_steps.append(f"Step{step}: long_press({x},{y}) {thought[:40]}")
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.LONG_PRESS,
                        description=f"[极速规划] {thought or '长按控件'}",
                        point=Point(x=x, y=y),
                        duration_ms=800,
                        timestamp=datetime.now(UTC),
                    )
                elif act == "swipe":
                    x1 = int(plan.get("x1", width // 2))
                    y1 = int(plan.get("y1", int(height * 0.75)))
                    x2 = int(plan.get("x2", width // 2))
                    y2 = int(plan.get("y2", int(height * 0.25)))
                    await asyncio.to_thread(actor.swipe, serial, x1, y1, x2, y2, 300)
                    recent_steps.append(f"Step{step}: swipe({x1},{y1}->{x2},{y2})")
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.SWIPE,
                        description=f"[极速规划] {thought or '滑动屏幕'}",
                        point=Point(x=x1, y=y1),
                        end_point=Point(x=x2, y=y2),
                        duration_ms=300,
                        timestamp=datetime.now(UTC),
                    )
                elif act == "input":
                    txt = str(plan.get("text", ""))
                    await asyncio.to_thread(actor.input_text, serial, txt)
                    recent_steps.append(f"Step{step}: input('{txt[:16]}')")
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.INPUT,
                        description=f"[极速规划] {thought or f'输入 {txt}'}",
                        text=txt,
                        timestamp=datetime.now(UTC),
                    )
                elif act == "keyevent":
                    key = str(plan.get("keycode", "BACK")).upper()
                    code_map = {"BACK": 4, "HOME": 3, "ENTER": 66}
                    await asyncio.to_thread(actor.keyevent, serial, code_map.get(key, key))
                    recent_steps.append(f"Step{step}: keyevent({key})")
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.KEYEVENT,
                        description=f"[极速规划] {thought or f'按键 {key}'}",
                        text=key,
                        timestamp=datetime.now(UTC),
                    )
                else:
                    await asyncio.sleep(0.6)
                    recent_steps.append(f"Step{step}: wait")
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=serial,
                        step=step,
                        action_type=ActionType.WAIT,
                        description=f"[极速规划] {thought or '等待界面响应'}",
                        timestamp=datetime.now(UTC),
                    )

                await asyncio.sleep(0.3)

            yield ActionEvent(
                task_id=task_id,
                device_serial=serial,
                step=step + 1,
                action_type=ActionType.DONE,
                description=f"已达到最大步数 ({request.max_steps})，停止执行。",
                timestamp=datetime.now(UTC),
            )
        finally:
            if owns_client:
                await client.aclose()
            self._stopped_tasks.discard(task_id)
            self._pending_hints.pop(task_id, None)
