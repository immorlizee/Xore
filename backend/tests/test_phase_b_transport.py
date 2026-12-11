"""Unit, protocol, WebSocket, AI engine, and API tests for Phase B (1A + 2B TransportAdapter)."""

from __future__ import annotations

import hashlib
import json
import struct
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import routes, ws
from app.devices.adb import DD_REMOTE_PACKAGE, ADBManager
from app.devices.dd_remote_protocol import (
    PACKET_TYPE_AUDIO,
    PACKET_TYPE_H264,
    PACKET_TYPE_JPEG,
    DDRemoteHostStatus,
    DDRemoteProtocolClient,
    DDRemoteProtocolError,
    build_dd_remote_jpeg_packet,
    extract_spki_sha256_from_der_cert,
    parse_dd_remote_ws_packet,
)
from app.devices.transport import (
    DDRemoteVirtualTransport,
    ScrcpyAdbTransport,
    TransportManager,
)
from app.engines.uitars import UITarsEngine
from app.main import app
from app.schemas.action import ActionType, EngineMode, TaskRequest
from app.schemas.device import DeviceConnectionType, DeviceInfo, DeviceState
from app.schemas.transport import (
    DDRemotePairRequest,
    DDRemoteUnlockRequest,
    TransportChannel,
    TransportConfigureRequest,
    VirtualDisplayInfo,
    VirtualDisplayLaunchRequest,
)

client = TestClient(app)


def _der_tlv(tag: int, value: bytes) -> bytes:
    n = len(value)
    if n < 0x80:
        length_bytes = bytes([n])
    elif n <= 0xFF:
        length_bytes = bytes([0x81, n])
    else:
        length_bytes = bytes([0x82, (n >> 8) & 0xFF, n & 0xFF])
    return bytes([tag]) + length_bytes + value


def _build_synthetic_der_cert(*, include_v3_version: bool) -> tuple[bytes, str]:
    """Construct a valid minimal ASN.1 DER X.509 certificate and expected SPKI SHA-256."""
    spki_inner = _der_tlv(0x30, _der_tlv(0x06, b"\x2a\x86\x48\xce\x3d\x02\x01")) + _der_tlv(
        0x03, b"\x00" + b"\x04" + bytes(range(64))
    )
    spki_der = _der_tlv(0x30, spki_inner)
    expected_sha256 = hashlib.sha256(spki_der).hexdigest()

    tbs_fields: list[bytes] = []
    if include_v3_version:
        # [0] EXPLICIT Version (v3 = 2)
        tbs_fields.append(_der_tlv(0xA0, _der_tlv(0x02, b"\x02")))
    tbs_fields.extend(
        [
            _der_tlv(0x02, b"\x01\x23\x45"),  # serialNumber
            _der_tlv(0x30, _der_tlv(0x06, b"\x2a\x86\x48\xce\x3d\x04\x03\x02")),  # signature
            _der_tlv(
                0x30, _der_tlv(0x31, _der_tlv(0x30, _der_tlv(0x06, b"\x55\x04\x03")))
            ),  # issuer
            _der_tlv(0x30, _der_tlv(0x17, b"260101000000Z") + _der_tlv(0x17, b"360101000000Z")),
            _der_tlv(
                0x30, _der_tlv(0x31, _der_tlv(0x30, _der_tlv(0x06, b"\x55\x04\x03")))
            ),  # subject
            spki_der,
        ]
    )
    tbs_der = _der_tlv(0x30, b"".join(tbs_fields))
    sig_alg = _der_tlv(0x30, _der_tlv(0x06, b"\x2a\x86\x48\xce\x3d\x04\x03\x02"))
    sig_val = _der_tlv(0x03, b"\x00" + b"\xaa" * 64)
    cert_der = _der_tlv(0x30, tbs_der + sig_alg + sig_val)
    return cert_der, expected_sha256


def test_der_spki_extraction_and_dd_remote_binary_packets() -> None:
    cert_v3, spki_v3 = _build_synthetic_der_cert(include_v3_version=True)
    assert extract_spki_sha256_from_der_cert(cert_v3) == spki_v3

    cert_v1, spki_v1 = _build_synthetic_der_cert(include_v3_version=False)
    assert extract_spki_sha256_from_der_cert(cert_v1) == spki_v1

    with pytest.raises(ValueError):
        extract_spki_sha256_from_der_cert(b"\x30\x80\x00\x00")  # Indefinite BER rejected

    fake_jpeg = b"\xff\xd8\xff\xe0test-jpeg-frame\xff\xd9"
    jpeg_pkt = build_dd_remote_jpeg_packet(fake_jpeg, frame_at_ms=1733600000123)
    parsed_jpeg = parse_dd_remote_ws_packet(jpeg_pkt)
    assert parsed_jpeg.packet_type == PACKET_TYPE_JPEG
    assert parsed_jpeg.is_jpeg is True
    assert parsed_jpeg.frame_at_ms == 1733600000123
    assert parsed_jpeg.payload == fake_jpeg

    h264_pkt = (
        bytes([PACKET_TYPE_H264, 0x01]) + struct.pack(">iq", 7, 999888) + b"\x00\x00\x00\x01\x65"
    )
    parsed_h264 = parse_dd_remote_ws_packet(h264_pkt)
    assert parsed_h264.is_h264 is True
    assert parsed_h264.is_keyframe is True
    assert parsed_h264.stream_id == 7
    assert parsed_h264.pts_us == 999888

    audio_pkt = bytes([PACKET_TYPE_AUDIO]) + b"opus-frame"
    parsed_audio = parse_dd_remote_ws_packet(audio_pkt)
    assert parsed_audio.packet_type == PACKET_TYPE_AUDIO
    assert parsed_audio.payload == b"opus-frame"


def test_adb_virtual_display_parsing_and_display_id_commands(monkeypatch) -> None:
    sample_dumpsys = (
        "DISPLAY MANAGER (dumpsys display)\n"
        "  Logical Displays: size=2\n"
        "  Display 0:\n"
        "    mDisplayId=0\n"
        "    mLayerStack=0\n"
        '    DisplayDeviceInfo{"内置屏幕": uniqueId="local:0", 1080 x 2400, '
        "modeId 1, density 440, state OFF}\n"
        "  Display 2:\n"
        "    mDisplayId=2\n"
        '    DisplayDeviceInfo{"DD-Remote Virtual": '
        'uniqueId="virtual:com.ybblab.ddremote,2000,DD-Remote,0", '
        "900 x 2000, modeId 3, defaultModeId 3, density 360, state ON, "
        "owner com.ybblab.ddremote (uid 2000)}\n"
    )
    vdisplays = ADBManager.parse_virtual_displays(sample_dumpsys)
    assert len(vdisplays) == 1
    assert vdisplays[0].display_id == 2
    assert vdisplays[0].owner_package == DD_REMOTE_PACKAGE
    assert vdisplays[0].width == 900
    assert vdisplays[0].height == 2000
    assert vdisplays[0].density_dpi == 360
    assert vdisplays[0].state == "ON"

    assert (
        ADBManager.parse_screen_locked("mShowingLockscreen=true\nDisplay Power: state=OFF") is True
    )
    assert (
        ADBManager.parse_screen_locked("mShowingLockscreen=false\nDisplay Power: state=ON") is False
    )

    recorded_cmds: list[list[str]] = []
    adb = ADBManager(adb_path="adb")

    def fake_run(args: list[str]) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(args)
        if "forward" in args and "--list" in args:
            return subprocess.CompletedProcess(
                args, 0, stdout="192.168.1.88:5555 tcp:51234 tcp:47820\n", stderr=""
            )
        if "resolve-activity" in args:
            return subprocess.CompletedProcess(
                args, 0, stdout="priority=0\ncom.android.settings/.Settings\n", stderr=""
            )
        return subprocess.CompletedProcess(args, 0, stdout="Starting: Intent", stderr="")

    monkeypatch.setattr(adb, "_run", fake_run)

    # Reuses existing adb forward port
    fwd = adb.ensure_port_forward("192.168.1.88:5555", remote_port=47820)
    assert fwd == 51234

    # display_id > 0 injects `-d <displayId>`
    assert adb.tap("192.168.1.88:5555", 120, 340, display_id=2) is True
    assert recorded_cmds[-1] == [
        "-s",
        "192.168.1.88:5555",
        "shell",
        "input",
        "-d",
        "2",
        "tap",
        "120",
        "340",
    ]

    # Default display_id=None omits `-d` for 100% backward compatibility
    assert adb.tap("c4afe37a", 120, 340) is True
    assert recorded_cmds[-1] == ["-s", "c4afe37a", "shell", "input", "tap", "120", "340"]

    ok, _ = adb.launch_on_display("192.168.1.88:5555", "com.android.settings", display_id=2)
    assert ok is True
    assert recorded_cmds[-1] == [
        "-s",
        "192.168.1.88:5555",
        "shell",
        "am",
        "start",
        "--display",
        "2",
        "-n",
        "com.android.settings/.Settings",
    ]

    with pytest.raises(ValueError):
        adb.launch_on_display("192.168.1.88:5555", "com.bad;rm -rf /", display_id=2)


class _FakeADB(ADBManager):
    def __init__(self, *, sdk_int: int, android_ver: str, locked: bool = False) -> None:
        super().__init__(adb_path="adb")
        self.sdk_int_val = sdk_int
        self.android_ver = android_ver
        self.locked = locked
        self.dd_installed = sdk_int >= 33
        self.vdisplays: list[VirtualDisplayInfo] = []
        self.taps: list[tuple[str, int, int, int | None]] = []
        self.swipes: list[tuple[str, int, int, int, int, int, int | None]] = []

    def get_device(self, serial: str, include_details: bool = True) -> DeviceInfo | None:
        if serial == "missing":
            return None
        conn = DeviceConnectionType.LAN_WIRELESS if ":" in serial else DeviceConnectionType.USB
        return DeviceInfo(
            serial=serial,
            state=DeviceState.ONLINE,
            connection_type=conn,
            remote_addr=serial if ":" in serial else "192.168.31.178",
            model="FakePhone",
            resolution="1080x2400",
            android_version=self.android_ver,
        )

    def get_sdk_int(self, serial: str) -> int | None:
        return self.sdk_int_val

    def is_screen_locked(self, serial: str) -> bool:
        return self.locked

    def is_package_installed(self, serial: str, package_name: str = DD_REMOTE_PACKAGE) -> bool:
        return self.dd_installed

    def list_virtual_displays(self, serial: str) -> list[VirtualDisplayInfo]:
        return list(self.vdisplays)

    def ensure_port_forward(
        self, serial: str, remote_port: int = 47820, local_port: int = 0
    ) -> int | None:
        return 54782

    def get_screen_size(self, serial: str) -> tuple[int, int]:
        return 1080, 2400

    def capture_screenshot_png(self, serial: str, display_id: int | None = None) -> bytes | None:
        tag = f"d{display_id or 0}".encode("ascii")
        return b"\x89PNG\r\n\x1a\n" + tag

    def tap(self, serial: str, x: int, y: int, display_id: int | None = None) -> bool:
        self.taps.append((serial, x, y, display_id))
        return True

    def swipe(
        self,
        serial: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        display_id: int | None = None,
    ) -> bool:
        self.swipes.append((serial, x1, y1, x2, y2, duration_ms, display_id))
        return True


class _FakeDDClient(DDRemoteProtocolClient):
    def __init__(self) -> None:
        super().__init__(timeout=1.0)
        self.spki = "a" * 64
        self.actions: list[tuple[str, dict[str, Any]]] = []
        self.jpeg_frame = b"\xff\xd8\xff\xe0virtual-screen-jpeg\xff\xd9"

    def probe_spki_sha256(self, host: str, port: int = 47820) -> str:
        return self.spki

    def pair(
        self,
        host: str,
        port: int,
        code: str,
        *,
        expected_spki_sha256: str | None = None,
        client_name: str = "Xore Desktop",
    ) -> dict[str, Any]:
        if expected_spki_sha256 and expected_spki_sha256 != self.spki:
            raise DDRemoteProtocolError(
                "SPKI mismatch", status_code=403, error_code="spki_mismatch"
            )
        return {
            "token": "dd-secret-bearer-token",
            "device_id": "ctrl-1",
            "device_name": client_name,
            "spki_sha256": self.spki,
        }

    def unlock(
        self,
        host: str,
        port: int,
        token: str,
        password: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> str:
        if password != "888666":
            raise DDRemoteProtocolError(
                "wrong_password", status_code=403, error_code="wrong_password"
            )
        return "dd-unlock-grant-xyz"

    def get_status(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> DDRemoteHostStatus:
        return DDRemoteHostStatus(
            ok=True,
            display_id=3,
            width=900,
            height=1900,
            density_dpi=360,
            spki_sha256=self.spki,
        )

    def fetch_jpeg_frame(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        *,
        pinned_spki_sha256: str | None = None,
    ) -> bytes | None:
        return self.jpeg_frame

    def send_action(
        self,
        host: str,
        port: int,
        token: str,
        unlock_grant: str,
        op: str,
        payload: dict[str, Any],
        *,
        pinned_spki_sha256: str | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        self.actions.append((op, payload))
        return True, {"ok": True}


def test_1a_auto_fallback_on_android11_and_virtual_display_on_android14(tmp_path: Path) -> None:
    # 1. Android 11 (< 13) MUST auto-fallback to ScrcpyAdbTransport even if DD_REMOTE_VIRTUAL set
    adb11 = _FakeADB(sdk_int=30, android_ver="11")
    dd = _FakeDDClient()
    mgr11 = TransportManager(
        adb=adb11, dd_client=dd, config_path=tmp_path / "t11.json", cache_ttl_sec=0.0
    )

    st_auto_11 = mgr11.get_status("c4afe37a")
    assert st_auto_11.active_channel == TransportChannel.SCRCPY_ADB
    assert st_auto_11.android_13_plus is False
    assert st_auto_11.active_display_id == 0
    assert st_auto_11.fallback_active is True
    assert isinstance(mgr11.get_adapter("c4afe37a"), ScrcpyAdbTransport)

    res_force_11 = mgr11.configure_device(
        "c4afe37a",
        TransportConfigureRequest(preferred_mode=TransportChannel.DD_REMOTE_VIRTUAL),
    )
    assert res_force_11.status.active_channel == TransportChannel.SCRCPY_ADB
    assert res_force_11.status.fallback_active is True

    # 2. Android 14 (SDK 34, wireless + lockscreen): pair + unlock activates displayId=3
    adb14 = _FakeADB(sdk_int=34, android_ver="14", locked=True)
    mgr14 = TransportManager(
        adb=adb14, dd_client=dd, config_path=tmp_path / "t14.json", cache_ttl_sec=0.0
    )
    serial14 = "192.168.31.200:5555"

    # Before pairing -> graceful fallback to ScrcpyAdbTransport
    st_unpaired = mgr14.get_status(serial14)
    assert st_unpaired.active_channel == TransportChannel.SCRCPY_ADB
    assert st_unpaired.fallback_active is True

    # Pair with wrong SPKI -> rejected
    bad_pair = mgr14.pair_dd_remote(
        serial14,
        DDRemotePairRequest(code="123456", expected_spki_sha256="b" * 64),
    )
    assert bad_pair.success is False

    # Pair with valid code -> pinned SPKI & token stored (redacted in public status!)
    ok_pair = mgr14.pair_dd_remote(serial14, DDRemotePairRequest(code="123456"))
    assert ok_pair.success is True
    assert ok_pair.status.dd_remote_paired is True
    assert ok_pair.status.config.has_token is True
    assert "dd-secret-bearer-token" not in ok_pair.status.model_dump_json()

    # Unlock with wrong password -> fails cleanly
    bad_unlock = mgr14.unlock_dd_remote(serial14, DDRemoteUnlockRequest(password="000000"))
    assert bad_unlock.success is False

    # Unlock with right password -> activates DDRemoteVirtualTransport on displayId=3 (900x1900)!
    ok_unlock = mgr14.unlock_dd_remote(serial14, DDRemoteUnlockRequest(password="888666"))
    assert ok_unlock.success is True
    assert ok_unlock.status.active_channel == TransportChannel.DD_REMOTE_VIRTUAL
    assert ok_unlock.status.active_display_id == 3
    assert ok_unlock.status.active_resolution == "900x1900"
    assert isinstance(mgr14.get_adapter(serial14), DDRemoteVirtualTransport)

    frame_bytes, mime = mgr14.capture_frame(serial14)
    assert mime == "image/jpeg"
    assert frame_bytes == dd.jpeg_frame

    assert mgr14.tap(serial14, 450, 950) is True
    assert mgr14.swipe(serial14, 100, 1500, 100, 400, duration_ms=280) is True
    assert mgr14.keyevent(serial14, 3) is True
    assert mgr14.input_text(serial14, "hello") is True
    launch_res = mgr14.launch_on_active_display(
        serial14,
        VirtualDisplayLaunchRequest(component_or_package="com.android.settings/.Settings"),
    )
    assert launch_res.success is True
    ops = [op for op, _ in dd.actions]
    assert ops == ["tap", "swipe", "key", "text", "launch"]


@pytest.mark.anyio
async def test_uitars_engine_operates_on_virtual_display_via_transport(
    tmp_path: Path, monkeypatch
) -> None:
    adb14 = _FakeADB(sdk_int=34, android_ver="14", locked=True)
    dd = _FakeDDClient()
    mgr = TransportManager(
        adb=adb14, dd_client=dd, config_path=tmp_path / "ut_t.json", cache_ttl_sec=0.0
    )
    serial = "100.88.1.9:5555"
    mgr.pair_dd_remote(serial, DDRemotePairRequest(code="654321"))
    mgr.unlock_dd_remote(serial, DDRemoteUnlockRequest(password="888666"))

    monkeypatch.setenv("XORE_UITARS_API_BASE", "http://uitars.local/v1")
    monkeypatch.setenv("XORE_UITARS_API_KEY", "test-key")

    captured_requests: list[dict[str, Any]] = []
    call_idx = 0

    def mock_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        call_idx += 1
        captured_requests.append(json.loads(request.content.decode("utf-8")))
        if call_idx == 1:
            reply = "Thought: 点击虚拟屏中心\nAction: click(start_box='(500,500)')"
        else:
            reply = "Thought: 完成\nAction: finished(content='已在独立虚拟屏完成操作')"
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": reply}}]},
        )

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(mock_handler))
    try:
        engine = UITarsEngine(adb=adb14, transport=mgr, http_client=mock_http, step_delay_sec=0.0)
        events = []
        async for ev in engine.run_task(
            "task-vdisp",
            TaskRequest(
                device_serial=serial,
                instruction="在锁屏虚拟屏点击中心",
                engine=EngineMode.UI_TARS,
                max_steps=4,
            ),
        ):
            events.append(ev)
    finally:
        await mock_http.aclose()

    assert any("displayId=3" in e.description and "900x1900" in e.description for e in events)
    assert events[-1].action_type == ActionType.DONE
    # Normalized (500, 500) on virtual screen 900x1900 -> (450, 950) sent to DD-Remote virtual tap!
    assert ("tap", {"x": 450, "y": 950}) in dd.actions
    first_img_url = captured_requests[0]["messages"][1]["content"][1]["image_url"]["url"]
    assert first_img_url.startswith("data:image/jpeg;base64,")


def test_transport_rest_and_ws_endpoints(tmp_path: Path, monkeypatch) -> None:
    adb14 = _FakeADB(sdk_int=34, android_ver="14", locked=True)
    dd = _FakeDDClient()
    mgr = TransportManager(
        adb=adb14, dd_client=dd, config_path=tmp_path / "api_t.json", cache_ttl_sec=0.0
    )
    monkeypatch.setattr(routes, "adb_manager", adb14)
    monkeypatch.setattr(routes, "transport_manager", mgr)
    monkeypatch.setattr(ws, "transport_manager", mgr)

    serial = "192.168.31.200:5555"

    # 1. GET transport status
    r_st = client.get(f"/api/v1/devices/{serial}/transport")
    assert r_st.status_code == 200
    assert r_st.json()["active_channel"] == "scrcpy_adb"

    # 2. Malicious host flag injection rejected with 400
    r_bad = client.put(
        f"/api/v1/devices/{serial}/transport/config",
        json={"preferred_mode": "auto", "host": "-H", "port": 47820},
    )
    assert r_bad.status_code == 400

    # 3. Pair & Unlock via REST -> upgrades active_channel to dd_remote_virtual
    r_pair = client.post(
        f"/api/v1/devices/{serial}/transport/ddremote/pair",
        json={"code": "123456"},
    )
    assert r_pair.status_code == 200
    assert r_pair.json()["success"] is True

    r_unlock = client.post(
        f"/api/v1/devices/{serial}/transport/ddremote/unlock",
        json={"password": "888666"},
    )
    assert r_unlock.status_code == 200
    assert r_unlock.json()["status"]["active_channel"] == "dd_remote_virtual"
    assert r_unlock.json()["status"]["active_display_id"] == 3

    # 4. WebSocket `/api/v1/ws/screen/{serial}` streams virtual screen JPEG & routes tap
    with client.websocket_connect(f"/api/v1/ws/screen/{serial}?fps=15&mode=jpeg") as sock:
        frame = sock.receive_bytes()
        assert frame == dd.jpeg_frame
        sock.send_text(json.dumps({"type": "tap", "x": 321, "y": 654}))
        # Receive one more frame so the async server loop processes our tap message
        _ = sock.receive_bytes()

    assert ("tap", {"x": 321, "y": 654}) in dd.actions
