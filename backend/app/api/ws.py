"""WebSocket endpoints for real-time screen streaming, touch input, and AI action events."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.devices.adb import ADBManager
from app.devices.transport import TransportManager
from app.schemas.action import ActionEvent, ActionType, Bounds, Point

ws_router = APIRouter(prefix="/api/v1", tags=["ws"])
_adb = ADBManager()
transport_manager = TransportManager(adb=_adb)

# In-memory pub/sub for ActionEvent streams per device serial
_action_subscribers: dict[str, set[WebSocket]] = defaultdict(set)


async def broadcast_action_event(event: ActionEvent) -> None:
    """Broadcast an ActionEvent to all subscribed clients for the target device."""
    serial = event.device_serial
    payload = event.model_dump(mode="json")
    dead: list[WebSocket] = []
    for ws in list(_action_subscribers.get(serial, set())):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _action_subscribers[serial].discard(ws)


def _capture_frame_bytes(serial: str) -> bytes | None:
    """Capture active channel frame bytes (DD-Remote virtual screen JPEG or Scrcpy/ADB PNG)."""
    try:
        frame, _ = transport_manager.capture_frame(serial)
        return frame
    except Exception:
        return None


@ws_router.websocket("/ws/screen/{serial}")
async def ws_screen_stream(websocket: WebSocket, serial: str, fps: int = 8) -> None:
    """Stream device frames over WebSocket and route touch/key commands via TransportAdapter."""
    await websocket.accept()
    clamped_fps = max(1, min(fps, 30))
    frame_interval = 1.0 / clamped_fps

    async def recv_controls() -> None:
        while True:
            raw = await websocket.receive_text()
            try:
                msg: dict[str, Any] = json.loads(raw)
            except json.JSONDecodeError:
                continue
            kind = msg.get("type")
            if kind == "tap" and "x" in msg and "y" in msg:
                await asyncio.to_thread(
                    transport_manager.tap,
                    serial,
                    int(msg["x"]),
                    int(msg["y"]),
                )
            elif kind == "swipe" and all(k in msg for k in ("x1", "y1", "x2", "y2")):
                dur = int(msg.get("duration_ms", 300))
                await asyncio.to_thread(
                    transport_manager.swipe,
                    serial,
                    int(msg["x1"]),
                    int(msg["y1"]),
                    int(msg["x2"]),
                    int(msg["y2"]),
                    dur,
                )
            elif kind == "keyevent" and "keycode" in msg:
                await asyncio.to_thread(
                    transport_manager.keyevent,
                    serial,
                    msg["keycode"],
                )
            elif kind == "input_text" and isinstance(msg.get("text"), str):
                await asyncio.to_thread(
                    transport_manager.input_text,
                    serial,
                    msg["text"],
                )

    recv_task = asyncio.create_task(recv_controls())
    try:
        while True:
            started = asyncio.get_running_loop().time()
            frame = await asyncio.to_thread(_capture_frame_bytes, serial)
            if frame:
                await websocket.send_bytes(frame)
            elapsed = asyncio.get_running_loop().time() - started
            await asyncio.sleep(max(0.05, frame_interval - elapsed))
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        recv_task.cancel()


@ws_router.websocket("/ws/actions/{serial}")
async def ws_action_events(websocket: WebSocket, serial: str) -> None:
    """Subscribe to real-time AI ActionEvent stream for the Canvas/SVG overlay."""
    await websocket.accept()
    _action_subscribers[serial].add(websocket)
    try:
        while True:
            # Keep connection alive; ignore client pings/messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        _action_subscribers[serial].discard(websocket)


@ws_router.post("/devices/{serial}/actions/demo", response_model=ActionEvent)
async def trigger_demo_action(serial: str) -> ActionEvent:
    """Emit a synthetic ActionEvent to verify the Canvas/SVG overlay end-to-end."""
    now = datetime.now(UTC)
    event = ActionEvent(
        task_id="demo-overlay",
        device_serial=serial,
        step=1,
        action_type=ActionType.CLICK,
        description="示例高亮：点击屏幕中心区域",
        point=Point(x=540, y=1200),
        bounds=Bounds(x1=360, y1=1080, x2=720, y2=1320),
        duration_ms=260,
        timestamp=now,
    )
    await broadcast_action_event(event)
    return event
