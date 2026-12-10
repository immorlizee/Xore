"""V2 UI-TARS pure-vision ControlEngine adapter (OpenAI-compatible Vision API + ADB)."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx

from app.devices.adb import ADBManager
from app.engines.base import ControlEngine
from app.engines.mobilerun import _load_dotenv_if_present
from app.schemas.action import ActionEvent, ActionType, Bounds, Point, TaskRequest
from app.schemas.device import DeviceState

if TYPE_CHECKING:
    from app.devices.transport import TransportManager

_UITARS_SYSTEM_PROMPT = (
    "You are UI-TARS, a GUI agent operating an Android smartphone screen.\n"
    "Given the user's task instruction and the current screenshot, output your reasoning "
    "and ONE next action in exact format:\n\n"
    "Thought: <concise Chinese explanation of current screen and target UI element>\n"
    "Action: <one action call>\n\n"
    "Available actions (coordinates in [0, 1000] normalized space where (0,0) is top-left "
    "and (1000,1000) is bottom-right):\n"
    "- click(start_box='(x,y)')\n"
    "- long_press(start_box='(x,y)')\n"
    "- scroll(start_box='(x,y)', direction='down|up|left|right')\n"
    "- drag(start_box='(x1,y1)', end_box='(x2,y2)')\n"
    "- type(content='text to enter')\n"
    "- press_back()\n"
    "- press_home()\n"
    "- wait()\n"
    "- finished(content='summary of completion')\n"
)

_THOUGHT_RE = re.compile(r"Thought:\s*(.+?)(?:\nAction:|\Z)", re.DOTALL | re.IGNORECASE)
_ACTION_LINE_RE = re.compile(r"Action:\s*(.+)", re.IGNORECASE)
_BOX_TUPLE_RE = re.compile(
    r"[\(\[]\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)"
    r"(?:\s*,\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?))?\s*[\)\]]"
)
_START_BOX_ARG_RE = re.compile(r"start_box\s*=\s*['\"]?([^\)'\"]+[\)\]])['\"]?")
_END_BOX_ARG_RE = re.compile(r"end_box\s*=\s*['\"]?([^\)'\"]+[\)\]])['\"]?")
_DIRECTION_RE = re.compile(r"direction\s*=\s*['\"](down|up|left|right)['\"]", re.IGNORECASE)
_CONTENT_RE = re.compile(r"content\s*=\s*['\"](.*?)['\"]\s*\)", re.DOTALL)


@dataclass
class ParsedUITarsAction:
    action_type: ActionType
    thought: str
    raw_action: str
    point: Point | None = None
    end_point: Point | None = None
    bounds: Bounds | None = None
    text: str | None = None
    duration_ms: int | None = None


def compress_vision_frame(
    frame_bytes: bytes,
    frame_mime: str,
    max_side: int = 768,
    quality: int = 78,
) -> tuple[bytes, str]:
    """Guardrail #5: Resize screenshot to max_side=768px JPEG (~35KB) to cut vision tokens >60%."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(frame_bytes)) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if max(w, h) > max_side:
                rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=quality, optimize=True)
            return out.getvalue(), "image/jpeg"
    except Exception:
        return frame_bytes, frame_mime


def detect_uitars_env() -> dict[str, str | None]:
    """Read UI-TARS Vision API configuration from ai_config.json or environment / backend/.env."""
    try:
        from app.api.ai_config import load_ai_config

        ai_cfg = load_ai_config()
        active = next(
            (p for p in ai_cfg.profiles if p.id == ai_cfg.active_vision_id and p.enabled),
            None,
        )
        local_no_key = bool(active and active.provider in {"self_hosted", "ollama"})
        has_auth = bool(active and (active.api_key.strip() or local_no_key))
        if active and active.base_url and has_auth:
            return {
                "api_base": active.base_url,
                "api_key": active.api_key.strip() or "EMPTY",
                "model": active.model,
                "display_name": active.name,
                "coord_scale": os.environ.get("XORE_UITARS_COORD_SCALE", "1000"),
            }
    except Exception:
        pass

    _load_dotenv_if_present()
    api_base = os.environ.get("XORE_UITARS_API_BASE")
    api_key = (
        os.environ.get("XORE_UITARS_API_KEY")
        or os.environ.get("XORE_LLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    )
    model = os.environ.get("XORE_UITARS_MODEL", "UI-TARS-1.5-7B")
    coord_scale = os.environ.get("XORE_UITARS_COORD_SCALE", "1000")
    return {
        "api_base": api_base,
        "api_key": api_key,
        "model": model,
        "coord_scale": coord_scale,
    }


def resolve_coordinates(
    raw_x: float,
    raw_y: float,
    width: int,
    height: int,
    scale_mode: str = "1000",
) -> Point:
    """Convert UI-TARS normalized (`[0,1000]` / `[0,1]`) or pixel coords to screen pixels."""
    mode = scale_mode.lower().strip()
    if mode == "normalized" or (
        mode == "auto"
        and (isinstance(raw_x, float) or isinstance(raw_y, float))
        and 0.0 <= raw_x <= 1.0
        and 0.0 <= raw_y <= 1.0
        and (raw_x not in (0, 1) or raw_y not in (0, 1))
    ):
        px = round(raw_x * width)
        py = round(raw_y * height)
    elif mode == "1000" or (mode == "auto" and 0.0 <= raw_x <= 1000.0 and 0.0 <= raw_y <= 1000.0):
        px = round((raw_x / 1000.0) * width)
        py = round((raw_y / 1000.0) * height)
    else:
        px = round(raw_x)
        py = round(raw_y)

    clamped_x = max(0, min(max(width - 1, 0), px))
    clamped_y = max(0, min(max(height - 1, 0), py))
    return Point(x=clamped_x, y=clamped_y)


def parse_uitars_response(
    raw_output: str,
    width: int,
    height: int,
    scale_mode: str = "1000",
) -> ParsedUITarsAction:
    """Parse UI-TARS `Thought: ... Action: ...` text into a structured Xore action."""
    thought_match = _THOUGHT_RE.search(raw_output)
    thought = thought_match.group(1).strip() if thought_match else ""

    action_match = _ACTION_LINE_RE.search(raw_output)
    action_str = action_match.group(1).strip() if action_match else raw_output.strip()
    lower_act = action_str.lower()

    def _parse_box_match(m: re.Match[str]) -> tuple[Point, Bounds | None]:
        x1, y1 = float(m.group(1)), float(m.group(2))
        if m.group(3) is not None and m.group(4) is not None:
            x2, y2 = float(m.group(3)), float(m.group(4))
            p1 = resolve_coordinates(x1, y1, width, height, scale_mode=scale_mode)
            p2 = resolve_coordinates(x2, y2, width, height, scale_mode=scale_mode)
            center = Point(x=(p1.x + p2.x) // 2, y=(p1.y + p2.y) // 2)
            box = Bounds(
                x1=min(p1.x, p2.x),
                y1=min(p1.y, p2.y),
                x2=max(p1.x, p2.x),
                y2=max(p1.y, p2.y),
            )
            return center, box
        pt = resolve_coordinates(x1, y1, width, height, scale_mode=scale_mode)
        return pt, None

    def _extract_start() -> tuple[Point | None, Bounds | None]:
        arg_m = _START_BOX_ARG_RE.search(action_str)
        target = arg_m.group(1) if arg_m else action_str
        m = _BOX_TUPLE_RE.search(target)
        if not m:
            return None, None
        return _parse_box_match(m)

    if lower_act.startswith("finished"):
        cm = _CONTENT_RE.search(action_str)
        summary = cm.group(1).strip() if cm else "任务已完成"
        combined = f"{thought} | {summary}".strip(" |") if thought else summary
        return ParsedUITarsAction(
            action_type=ActionType.DONE,
            thought=combined,
            raw_action=action_str,
        )

    if lower_act.startswith("click"):
        pt, box = _extract_start()
        if pt is None:
            return ParsedUITarsAction(
                action_type=ActionType.ERROR,
                thought=f"UI-TARS click 缺少有效坐标: {action_str}",
                raw_action=action_str,
            )
        return ParsedUITarsAction(
            action_type=ActionType.CLICK,
            thought=thought or f"视觉点击 ({pt.x}, {pt.y})",
            raw_action=action_str,
            point=pt,
            bounds=box,
        )

    if lower_act.startswith("long_press"):
        pt, box = _extract_start()
        if pt is None:
            return ParsedUITarsAction(
                action_type=ActionType.ERROR,
                thought=f"UI-TARS long_press 缺少有效坐标: {action_str}",
                raw_action=action_str,
            )
        return ParsedUITarsAction(
            action_type=ActionType.LONG_PRESS,
            thought=thought or f"视觉长按 ({pt.x}, {pt.y})",
            raw_action=action_str,
            point=pt,
            end_point=pt,
            bounds=box,
            duration_ms=800,
        )

    if lower_act.startswith("drag") or lower_act.startswith("swipe"):
        sm_arg = _START_BOX_ARG_RE.search(action_str)
        em_arg = _END_BOX_ARG_RE.search(action_str)
        all_boxes = list(_BOX_TUPLE_RE.finditer(action_str))
        if sm_arg and em_arg:
            sm = _BOX_TUPLE_RE.search(sm_arg.group(1))
            em = _BOX_TUPLE_RE.search(em_arg.group(1))
            if sm and em:
                p1, _ = _parse_box_match(sm)
                p2, _ = _parse_box_match(em)
            else:
                return ParsedUITarsAction(
                    action_type=ActionType.ERROR,
                    thought=f"UI-TARS drag 缺少起止坐标: {action_str}",
                    raw_action=action_str,
                )
        elif len(all_boxes) >= 2:
            p1, _ = _parse_box_match(all_boxes[0])
            p2, _ = _parse_box_match(all_boxes[1])
        else:
            return ParsedUITarsAction(
                action_type=ActionType.ERROR,
                thought=f"UI-TARS drag 缺少起止坐标: {action_str}",
                raw_action=action_str,
            )
        return ParsedUITarsAction(
            action_type=ActionType.SWIPE,
            thought=thought or "视觉拖拽滑动",
            raw_action=action_str,
            point=p1,
            end_point=p2,
            duration_ms=350,
        )

    if lower_act.startswith("scroll"):
        start_pt, _ = _extract_start()
        start = start_pt or Point(x=width // 2, y=height // 2)
        dm = _DIRECTION_RE.search(action_str)
        direction = dm.group(1).lower() if dm else "down"
        dy = round(height * 0.28)
        dx = round(width * 0.32)
        if direction == "down":
            # Scroll down content -> finger swipes upward
            end = Point(x=start.x, y=max(0, start.y - dy))
        elif direction == "up":
            end = Point(x=start.x, y=min(height - 1, start.y + dy))
        elif direction == "left":
            end = Point(x=min(width - 1, start.x + dx), y=start.y)
        else:
            end = Point(x=max(0, start.x - dx), y=start.y)
        return ParsedUITarsAction(
            action_type=ActionType.SWIPE,
            thought=thought or f"视觉滚动 ({direction})",
            raw_action=action_str,
            point=start,
            end_point=end,
            duration_ms=320,
        )

    if lower_act.startswith("type"):
        cm = _CONTENT_RE.search(action_str)
        content = cm.group(1) if cm else ""
        return ParsedUITarsAction(
            action_type=ActionType.INPUT,
            thought=thought or f"输入文本: {content}",
            raw_action=action_str,
            text=content,
        )

    if lower_act.startswith("press_back"):
        return ParsedUITarsAction(
            action_type=ActionType.KEYEVENT,
            thought=thought or "按下返回键",
            raw_action=action_str,
            text="4",
        )

    if lower_act.startswith("press_home"):
        return ParsedUITarsAction(
            action_type=ActionType.KEYEVENT,
            thought=thought or "按下主页键",
            raw_action=action_str,
            text="3",
        )

    if lower_act.startswith("wait"):
        return ParsedUITarsAction(
            action_type=ActionType.WAIT,
            thought=thought or "等待界面稳定",
            raw_action=action_str,
            duration_ms=1000,
        )

    return ParsedUITarsAction(
        action_type=ActionType.THINK,
        thought=thought or action_str[:200],
        raw_action=action_str,
    )


class UITarsEngine(ControlEngine):
    """Pure-vision GUI agent engine using UI-TARS over OpenAI-compatible Vision API."""

    name = "ui_tars"

    def __init__(
        self,
        adb: ADBManager | None = None,
        transport: TransportManager | None = None,
        http_client: httpx.AsyncClient | None = None,
        step_delay_sec: float = 0.4,
    ) -> None:
        self._adb = adb or ADBManager()
        self._transport = transport
        self._external_client = http_client
        self._step_delay_sec = step_delay_sec
        self._stopped_tasks: set[str] = set()
        self._pending_hints: dict[str, list[str]] = {}

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        dev = await asyncio.to_thread(self._adb.get_device, device_serial, False)
        if dev is None or dev.state != DeviceState.ONLINE:
            return False, f"ADB 设备 {device_serial} 未连接或未在线。"

        cfg = detect_uitars_env()
        if not cfg["api_base"]:
            return (
                False,
                "未配置 UI-TARS 视觉接口（请在 backend/.env 中设置 XORE_UITARS_API_BASE）。",
            )
        return True, f"UI-TARS ({cfg['model']}) 接口已配置。"

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        self._pending_hints.pop(task_id, None)
        step = 0

        if task_id in self._stopped_tasks:
            self._stopped_tasks.discard(task_id)
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=step,
                action_type=ActionType.DONE,
                description="收到急停指令，已终止 UI-TARS 任务。",
                timestamp=datetime.now(UTC),
            )
            return

        ready, reason = await self.check_ready(request.device_serial)
        if not ready:
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=step + 1,
                action_type=ActionType.ERROR,
                description=reason,
                timestamp=datetime.now(UTC),
            )
            return

        cfg = detect_uitars_env()
        api_base = (cfg["api_base"] or "").rstrip("/")
        api_key = cfg["api_key"] or "EMPTY"
        model = cfg["model"] or "UI-TARS-1.5-7B"
        scale_mode = cfg["coord_scale"] or "1000"

        if self._transport is not None:
            width, height = await asyncio.to_thread(
                self._transport.get_resolution, request.device_serial
            )
            active_disp = await asyncio.to_thread(
                self._transport.get_active_display_id, request.device_serial
            )
        else:
            width, height = await asyncio.to_thread(
                self._adb.get_screen_size, request.device_serial
            )
            active_disp = 0
        effective_goal = request.prompt_override or request.instruction

        disp_suffix = f", displayId={active_disp}" if active_disp > 0 else ""
        step += 1
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=step,
            action_type=ActionType.THINK,
            description=(
                f"已启动 UI-TARS 纯视觉引擎 ({model}, 分辨率 {width}x{height}{disp_suffix})"
            ),
            timestamp=datetime.now(UTC),
        )

        history_notes: list[str] = []
        extracted_facts: list[str] = []
        owns_client = self._external_client is None
        client = self._external_client or httpx.AsyncClient(timeout=45.0)

        try:
            for _ in range(request.max_steps):
                if task_id in self._stopped_tasks:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=request.device_serial,
                        step=step + 1,
                        action_type=ActionType.DONE,
                        description="收到急停指令，已终止 UI-TARS 任务。",
                        timestamp=datetime.now(UTC),
                    )
                    return

                # 1. Zero-latency H.264 video-stream frame (~50ms) first, fallback to transport/ADB
                from app.api.ws import get_latest_stream_frame_jpeg

                frame_bytes = await asyncio.to_thread(
                    get_latest_stream_frame_jpeg, request.device_serial
                )
                frame_mime = "image/jpeg"
                if not frame_bytes:
                    if self._transport is not None:
                        frame_bytes, frame_mime = await asyncio.to_thread(
                            self._transport.capture_frame, request.device_serial
                        )
                    else:
                        frame_bytes = await asyncio.to_thread(
                            self._adb.capture_screenshot_png, request.device_serial
                        )
                        frame_mime = "image/png"
                if not frame_bytes:
                    hint_msg = (
                        f"设备 {request.device_serial} 远端不可达，请在左侧切换至在线设备。"
                        if request.device_serial.startswith("ddremote:")
                        else "UI-TARS 无法获取屏幕画面帧（请确认设备在线且屏幕已解锁）。"
                    )
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=request.device_serial,
                        step=step + 1,
                        action_type=ActionType.ERROR,
                        description=hint_msg,
                        timestamp=datetime.now(UTC),
                    )
                    return

                # 2. Compress frame to max_side=768px JPEG to reduce vision tokens & upload latency
                frame_bytes, frame_mime = await asyncio.to_thread(
                    compress_vision_frame, frame_bytes, frame_mime
                )

                # Drain live human hints into persistent facts slot so sliding window never drops it
                queued_hints = self._pending_hints.pop(task_id, [])
                for h in queued_hints:
                    extracted_facts.append(f"人工纠偏:{h}")

                b64_img = base64.b64encode(frame_bytes).decode("ascii")
                facts_block = (
                    "\nKey facts: " + " | ".join(extracted_facts[-6:]) if extracted_facts else ""
                )
                history_block = (
                    "\nRecent 4 steps:\n" + "\n".join(history_notes[-4:]) if history_notes else ""
                )
                wire_lines: list[str] = []
                if hasattr(self._adb, "get_last_wireframe_summary"):
                    wire_lines = self._adb.get_last_wireframe_summary(request.device_serial)
                secure_block = ""
                if wire_lines:
                    joined = "\n".join(wire_lines[:35])
                    secure_block = (
                        f"\n[Note: Current Android screen has FLAG_SECURE enabled; "
                        f"screen size is {width}x{height}px. Visible UI elements:]\n{joined}"
                    )
                user_text = f"Task: {effective_goal}{facts_block}{history_block}{secure_block}"

                payload: dict[str, Any] = {
                    "model": model,
                    "temperature": 0.0,
                    "max_tokens": 384,
                    "messages": [
                        {"role": "system", "content": _UITARS_SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": user_text},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{frame_mime};base64,{b64_img}"},
                                },
                            ],
                        },
                    ],
                }

                try:
                    resp = await client.post(
                        f"{api_base}/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json=payload,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    raw_reply = str(data["choices"][0]["message"]["content"])
                except Exception as exc:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=request.device_serial,
                        step=step + 1,
                        action_type=ActionType.ERROR,
                        description=f"UI-TARS 视觉推理请求失败: {exc}",
                        timestamp=datetime.now(UTC),
                    )
                    return

                if task_id in self._stopped_tasks:
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=request.device_serial,
                        step=step + 1,
                        action_type=ActionType.DONE,
                        description="收到急停指令，已终止 UI-TARS 任务。",
                        timestamp=datetime.now(UTC),
                    )
                    return

                parsed = parse_uitars_response(
                    raw_reply, width=width, height=height, scale_mode=scale_mode
                )
                step += 1
                history_notes.append(f"Step {step}: {parsed.raw_action} ({parsed.thought[:80]})")

                # Execute physical or virtual display action via TransportManager / ADB
                actor = self._transport if self._transport is not None else self._adb
                if parsed.action_type == ActionType.CLICK and parsed.point:
                    await asyncio.to_thread(
                        actor.tap, request.device_serial, parsed.point.x, parsed.point.y
                    )
                elif parsed.action_type == ActionType.LONG_PRESS and parsed.point:
                    await asyncio.to_thread(
                        actor.swipe,
                        request.device_serial,
                        parsed.point.x,
                        parsed.point.y,
                        parsed.point.x,
                        parsed.point.y,
                        parsed.duration_ms or 800,
                    )
                elif parsed.action_type == ActionType.SWIPE and parsed.point and parsed.end_point:
                    await asyncio.to_thread(
                        actor.swipe,
                        request.device_serial,
                        parsed.point.x,
                        parsed.point.y,
                        parsed.end_point.x,
                        parsed.end_point.y,
                        parsed.duration_ms or 320,
                    )
                elif parsed.action_type == ActionType.INPUT and parsed.text is not None:
                    await asyncio.to_thread(actor.input_text, request.device_serial, parsed.text)
                elif parsed.action_type == ActionType.KEYEVENT and parsed.text is not None:
                    await asyncio.to_thread(actor.keyevent, request.device_serial, parsed.text)
                elif parsed.action_type == ActionType.WAIT:
                    await asyncio.sleep((parsed.duration_ms or 1000) / 1000.0)

                yield ActionEvent(
                    task_id=task_id,
                    device_serial=request.device_serial,
                    step=step,
                    action_type=parsed.action_type,
                    description=f"[UI-TARS] {parsed.thought}"[:400],
                    point=parsed.point,
                    end_point=parsed.end_point,
                    bounds=parsed.bounds,
                    text=parsed.text,
                    duration_ms=parsed.duration_ms,
                    timestamp=datetime.now(UTC),
                )

                if parsed.action_type in (ActionType.DONE, ActionType.ERROR):
                    return

                if self._step_delay_sec > 0:
                    await asyncio.sleep(self._step_delay_sec)

            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=step + 1,
                action_type=ActionType.ERROR,
                description=f"UI-TARS 已达到最大步数限制 ({request.max_steps}) 仍未完成任务。",
                timestamp=datetime.now(UTC),
            )
        finally:
            self._pending_hints.pop(task_id, None)
            self._stopped_tasks.discard(task_id)
            if owns_client:
                await client.aclose()

    async def stop_task(self, task_id: str) -> bool:
        self._stopped_tasks.add(task_id)
        return True

    async def send_hint(self, task_id: str, hint: str) -> bool:
        self._pending_hints.setdefault(task_id, []).append(hint)
        return True
