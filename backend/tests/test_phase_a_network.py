"""Unit, API, security, and real-host tests for Phase A (Tailscale 3A + Wireless ADB)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import routes
from app.devices.adb import (
    ADBManager,
    classify_device_serial,
    normalize_wireless_endpoint,
    validate_pairing_code,
)
from app.main import app
from app.schemas.device import DeviceConnectionType, DeviceInfo, DeviceState
from app.schemas.network import TailscaleConfig, WirelessDiscoverySource
from app.services.tailscale_manager import TailscaleManager, is_private_lan_ipv4, is_tailscale_ip

client = TestClient(app)


def test_tailscale_ip_and_lan_classification() -> None:
    assert is_tailscale_ip("100.64.0.1") is True
    assert is_tailscale_ip("100.127.255.254") is True
    assert is_tailscale_ip("fd7a:115c:a1e0::1234") is True
    assert is_tailscale_ip("phone.tailnet.ts.net") is True
    assert is_tailscale_ip("192.168.1.50") is False
    assert is_tailscale_ip("100.128.0.1") is False

    assert is_private_lan_ipv4("192.168.31.88") is True
    assert is_private_lan_ipv4("10.0.0.12") is True
    assert is_private_lan_ipv4("100.88.1.2") is False
    assert is_private_lan_ipv4("127.0.0.1") is False


def test_classify_device_serial_and_parse_devices() -> None:
    assert classify_device_serial("c4afe37a") == (DeviceConnectionType.USB, None)
    assert classify_device_serial("emulator-5554") == (DeviceConnectionType.USB, None)
    assert classify_device_serial("192.168.1.50:5555") == (
        DeviceConnectionType.LAN_WIRELESS,
        "192.168.1.50:5555",
    )
    assert classify_device_serial("100.92.10.5:5555") == (
        DeviceConnectionType.TAILSCALE_WIRELESS,
        "100.92.10.5:5555",
    )
    assert classify_device_serial("[fd7a:115c:a1e0::9]:5555") == (
        DeviceConnectionType.TAILSCALE_WIRELESS,
        "[fd7a:115c:a1e0::9]:5555",
    )
    assert classify_device_serial("adb-c4afe37a-xyz._adb-tls-connect._tcp") == (
        DeviceConnectionType.LAN_WIRELESS,
        "adb-c4afe37a-xyz._adb-tls-connect._tcp",
    )

    raw = (
        "List of devices attached\n"
        "c4afe37a               device product:lmi model:Redmi_K30_Pro device:lmi transport_id:1\n"
        "192.168.1.50:5555      device product:lmi model:Redmi_K30_Pro transport_id:2\n"
        "100.88.1.9:5555        unauthorized transport_id:3\n"
    )
    parsed = ADBManager.parse_devices_output(raw)
    assert len(parsed) == 3
    assert parsed[0].connection_type == DeviceConnectionType.USB
    assert parsed[1].connection_type == DeviceConnectionType.LAN_WIRELESS
    assert parsed[1].remote_addr == "192.168.1.50:5555"
    assert parsed[2].connection_type == DeviceConnectionType.TAILSCALE_WIRELESS
    assert parsed[2].state == DeviceState.UNAUTHORIZED


def test_normalize_wireless_endpoint_and_reject_flag_injection() -> None:
    assert normalize_wireless_endpoint("192.168.1.50", default_port=5555) == (
        "192.168.1.50:5555",
        "192.168.1.50",
        5555,
    )
    assert normalize_wireless_endpoint("100.88.1.2:41234", require_port=True) == (
        "100.88.1.2:41234",
        "100.88.1.2",
        41234,
    )
    assert normalize_wireless_endpoint("[fd7a:115c:a1e0::1]:5555") == (
        "[fd7a:115c:a1e0::1]:5555",
        "fd7a:115c:a1e0::1",
        5555,
    )

    for bad in ("-H", "--help", "192.168.1.1:99999", "192.168.1.1:0", "192.168.1.1;id", ""):
        with pytest.raises(ValueError):
            normalize_wireless_endpoint(bad)

    with pytest.raises(ValueError):
        normalize_wireless_endpoint("192.168.1.50", require_port=True)

    assert validate_pairing_code(" 482910 ") == "482910"
    for bad_code in ("-12345", "12", "123 456", "code;rm"):
        with pytest.raises(ValueError):
            validate_pairing_code(bad_code)


def test_parse_mdns_services() -> None:
    sample = (
        "List of discovered mdns services\n"
        "adb-c4afe37a-1a2b\t_adb-tls-connect._tcp.\t192.168.31.66:37555\n"
        "adb-c4afe37a-1a2b\t_adb-tls-pairing._tcp.\t192.168.31.66:42111\n"
    )
    eps = ADBManager.parse_mdns_services(sample, connected_serials={"192.168.31.66:37555"})
    assert len(eps) == 2
    assert eps[0].source == WirelessDiscoverySource.MDNS_CONNECT
    assert eps[0].requires_pairing is False
    assert eps[0].already_connected is True
    assert eps[1].source == WirelessDiscoverySource.MDNS_PAIRING
    assert eps[1].requires_pairing is True
    assert eps[1].port == 42111


def test_tailscale_config_persistence_and_soft_degradation(tmp_path: Path, monkeypatch) -> None:
    cfg_file = tmp_path / "network_config.json"
    mgr = TailscaleManager(config_path=cfg_file)

    # Default config must be enabled=True (3A)
    default_cfg = mgr.get_config()
    assert default_cfg.enabled is True
    assert default_cfg.prefer_lan_direct is True
    assert default_cfg.adb_over_tailscale is True

    # Simulate missing CLI -> soft degradation without raising
    monkeypatch.setattr(mgr, "resolve_cli_path", lambda _cfg=None: None)
    st_missing = mgr.get_status()
    assert st_missing.enabled is True
    assert st_missing.cli_installed is False
    assert st_missing.ready is False
    assert st_missing.degraded is True
    assert st_missing.backend_state == "NotInstalled"

    # Simulate NeedsLogin JSON
    needs_login_json = {
        "BackendState": "NeedsLogin",
        "AuthURL": "https://login.tailscale.com/a/example123",
        "Self": {"HostName": "dev-pc", "TailscaleIPs": None},
        "Health": ["Not logged in"],
    }
    st_login = TailscaleManager.parse_status_json(needs_login_json, default_cfg)
    assert st_login.ready is False
    assert st_login.degraded is True
    assert st_login.auth_url == "https://login.tailscale.com/a/example123"

    # Simulate Running JSON with LAN direct peer + remote Tailscale Android peer
    running_json = {
        "BackendState": "Running",
        "TailscaleIPs": ["100.70.1.1", "fd7a:115c:a1e0::1"],
        "Self": {"HostName": "xore-win"},
        "Peer": {
            "nodekey:1": {
                "HostName": "redmi-lan",
                "OS": "android",
                "TailscaleIPs": ["100.70.1.20"],
                "CurAddr": "192.168.31.90:41641",
                "Online": True,
            },
            "nodekey:2": {
                "HostName": "localhost",
                "DNSName": "xiaomi-23049rad8c.tail5f6e2e.ts.net.",
                "OS": "android",
                "TailscaleIPs": ["100.64.204.27"],
                "CurAddr": "[2409:8931:8a52::1]:47102",
                "Online": True,
            },
        },
    }
    st_running = TailscaleManager.parse_status_json(running_json, default_cfg)
    assert st_running.ready is True
    assert st_running.degraded is False
    assert len(st_running.peers) == 2
    by_name = {p.hostname: p for p in st_running.peers}
    # prefer_lan_direct=True picks RFC1918 CurAddr IP!
    assert by_name["redmi-lan"].recommended_adb_target == "192.168.31.90:5555"
    # Android HostName="localhost" resolves to DNSName short label, and public IPv6 CurAddr
    # does NOT override Tailscale 100.x.y.z target!
    assert by_name["xiaomi-23049rad8c"].recommended_adb_target == "100.64.204.27:5555"

    # Update config: disable prefer_lan_direct & custom port 5556
    saved = mgr.update_config(
        TailscaleConfig(
            enabled=True,
            prefer_lan_direct=False,
            adb_over_tailscale=True,
            default_adb_port=5556,
        )
    )
    assert saved.default_adb_port == 5556
    assert mgr.get_config().prefer_lan_direct is False
    st_no_lan = TailscaleManager.parse_status_json(running_json, mgr.get_config())
    by_name2 = {p.hostname: p for p in st_no_lan.peers}
    assert by_name2["redmi-lan"].recommended_adb_target == "100.70.1.20:5556"


def test_adb_wireless_connect_pair_disconnect_and_tcpip(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:1] == ["connect"]:
            target = args[1]
            if target.startswith("192.168.1.99"):
                return subprocess.CompletedProcess(
                    args, 0, stdout=f"cannot connect to {target}:10061", stderr=""
                )
            return subprocess.CompletedProcess(args, 0, stdout=f"connected to {target}", stderr="")
        if args[:1] == ["pair"]:
            return subprocess.CompletedProcess(
                args, 0, stdout=f"Successfully paired to {args[1]} [guid=adb-test]", stderr=""
            )
        if args[:1] == ["disconnect"]:
            return subprocess.CompletedProcess(args, 0, stdout="disconnected everything", stderr="")
        if "tcpip" in args:
            return subprocess.CompletedProcess(
                args, 0, stdout="restarting in TCP mode port: 5555", stderr=""
            )
        if "wlan0" in args:
            return subprocess.CompletedProcess(
                args,
                0,
                stdout="    inet 192.168.1.50/24 brd 192.168.1.255 scope global wlan0",
                stderr="",
            )
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    adb = ADBManager(adb_path="adb")
    monkeypatch.setattr(adb, "_run", fake_run)
    monkeypatch.setattr("app.devices.adb.time.sleep", lambda _s: None)

    # Exit code 0 with "cannot connect" MUST be treated as failure
    fail_conn = adb.connect_wireless("192.168.1.99:5555")
    assert fail_conn.success is False

    ok_conn = adb.connect_wireless("192.168.1.50")
    assert ok_conn.success is True
    assert ok_conn.address == "192.168.1.50:5555"

    ok_pair = adb.pair_wireless("192.168.1.50:39876", "654321")
    assert ok_pair.success is True

    ok_tcpip = adb.enable_tcpip("c4afe37a", port=5555, auto_connect=True)
    assert ok_tcpip.success is True
    assert ok_tcpip.address == "192.168.1.50:5555"

    ok_disc = adb.disconnect_wireless("192.168.1.50:5555")
    assert ok_disc.success is True


def test_network_and_wireless_api_routes(tmp_path: Path, monkeypatch) -> None:
    temp_ts = TailscaleManager(config_path=tmp_path / "net_cfg.json")
    monkeypatch.setattr(routes, "tailscale_manager", temp_ts)

    # 1. GET config & status (verifies non-blocking soft degrade on real host too)
    cfg_resp = client.get("/api/v1/network/tailscale/config")
    assert cfg_resp.status_code == 200
    assert cfg_resp.json()["enabled"] is True

    st_resp = client.get("/api/v1/network/tailscale")
    assert st_resp.status_code == 200
    st_body = st_resp.json()
    assert st_body["enabled"] is True
    assert "backend_state" in st_body

    # 2. Policy guard: disallow connecting to Tailscale IP when adb_over_tailscale=False
    put_resp = client.put(
        "/api/v1/network/tailscale/config",
        json={
            "enabled": True,
            "prefer_lan_direct": True,
            "adb_over_tailscale": False,
            "auth_mode": "system_cli",
            "default_adb_port": 5555,
            "cli_path": None,
        },
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["adb_over_tailscale"] is False

    blocked_resp = client.post(
        "/api/v1/devices/wireless/connect",
        json={"address": "100.88.12.34:5555"},
    )
    assert blocked_resp.status_code == 400
    assert "Tailscale" in blocked_resp.json()["detail"]

    # 3. Malicious flag injection attempt returns 400
    bad_pair = client.post(
        "/api/v1/devices/wireless/pair",
        json={"address": "-H:5555", "pairing_code": "123456"},
    )
    assert bad_pair.status_code == 400

    # 4. Discover route is NOT shadowed by /devices/{serial}
    monkeypatch.setattr(
        routes.adb_manager,
        "list_devices",
        lambda include_details=False: [
            DeviceInfo(
                serial="c4afe37a",
                state=DeviceState.ONLINE,
                connection_type=DeviceConnectionType.USB,
                model="Redmi_K30_Pro",
            )
        ],
    )
    monkeypatch.setattr(routes.adb_manager, "list_mdns_services", lambda connected_serials=None: [])
    monkeypatch.setattr(routes.adb_manager, "get_device_wlan_ip", lambda _s: "192.168.31.77")

    disc_resp = client.get("/api/v1/devices/wireless/discover")
    assert disc_resp.status_code == 200
    items = disc_resp.json()
    assert any(ep["source"] == "usb_wlan" and ep["address"] == "192.168.31.77:5555" for ep in items)
