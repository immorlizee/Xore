"""WebSocket endpoints for real-time screen streaming, touch input, and AI action events."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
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

# Latest H.264 GOP buffer (SPS+PPS+IDR+delta) per device for zero-latency frame extraction
_latest_h264_gop: dict[str, bytearray] = {}
_FFMPEG_PATH = shutil.which("ffmpeg")


def get_latest_stream_frame_jpeg(serial: str) -> bytes | None:
    """Decode the latest frame from the active H.264 stream buffer via ffmpeg (~30-80ms)."""
    gop = _latest_h264_gop.get(serial)
    if not gop or not _FFMPEG_PATH:
        return None
    raw = bytes(gop)
    try:
        proc = subprocess.run(
            [
                _FFMPEG_PATH,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "h264",
                "-i",
                "pipe:0",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-q:v",
                "3",
                "pipe:1",
            ],
            input=raw,
            capture_output=True,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            # Extract the last complete JPEG frame (SOI=FFD8 .. EOI=FFD9) from the GOP
            last_soi = proc.stdout.rfind(b"\xff\xd8")
            if last_soi != -1:
                return proc.stdout[last_soi:]
    except Exception:
        return None
    return None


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


def _extract_nal_units(buf: bytearray) -> list[bytes]:
    """Split Annex-B H.264 byte stream into complete NAL units (keeping 4-byte start codes)."""
    start_code = b"\x00\x00\x00\x01"
    units: list[bytes] = []
    pos = buf.find(start_code)
    if pos == -1:
        if len(buf) > 4:
            del buf[:-4]
        return units
    if pos > 0:
        del buf[:pos]

    while True:
        next_pos = buf.find(start_code, 4)
        if next_pos == -1:
            break
        units.append(bytes(buf[:next_pos]))
        del buf[:next_pos]
    return units


async def _stream_h264_loop(websocket: WebSocket, serial: str) -> None:
    """Stream hardware-encoded H.264 Annex-B NAL units via `adb exec-out screenrecord`."""
    # Send one instant initial still frame so static screens appear immediately
    init_frame = await asyncio.to_thread(_capture_frame_bytes, serial)
    if init_frame:
        await websocket.send_bytes(init_frame)

    while True:
        proc = await asyncio.create_subprocess_exec(
            _adb._adb_path,
            "-s",
            serial,
            "exec-out",
            "screenrecord",
            "--output-format=h264",
            "--size",
            "540x1200",
            "--bit-rate",
            "2500000",
            "-",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        buf = bytearray()
        sps = b""
        pps = b""
        sent_keyframe = False
        try:
            assert proc.stdout is not None
            while True:
                chunk = await proc.stdout.read(32768)
                if not chunk:
                    break
                buf.extend(chunk)
                for nal in _extract_nal_units(buf):
                    if len(nal) <= 4:
                        continue
                    nal_type = nal[4] & 0x1F
                    if nal_type == 7:
                        sps = nal
                    elif nal_type == 8:
                        pps = nal
                    elif nal_type == 5:
                        gop = bytearray(sps + pps + nal)
                        _latest_h264_gop[serial] = gop
                        payload = b"\x01" + bytes(gop)
                        await websocket.send_bytes(payload)
                        sent_keyframe = True
                    elif nal_type == 1 and sent_keyframe:
                        buf_gop = _latest_h264_gop.get(serial)
                        if buf_gop is not None and len(buf_gop) < 1_500_000:
                            buf_gop.extend(nal)
                        await websocket.send_bytes(b"\x00" + nal)
        finally:
            if proc.returncode is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
        await asyncio.sleep(0.1)


@ws_router.websocket("/ws/screen/{serial}")
async def ws_screen_stream(
    websocket: WebSocket,
    serial: str,
    fps: int = 8,
    mode: str = "h264",
) -> None:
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
            elif kind == "power":
                await asyncio.to_thread(
                    transport_manager.power_action,
                    serial,
                )
            elif kind == "input_text" and isinstance(msg.get("text"), str):
                await asyncio.to_thread(
                    transport_manager.input_text,
                    serial,
                    msg["text"],
                )

    recv_task = asyncio.create_task(recv_controls())
    try:
        if mode == "h264":
            await _stream_h264_loop(websocket, serial)
        else:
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
