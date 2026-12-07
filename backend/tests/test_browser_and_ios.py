"""Unit tests for Browser-only SPA static serving, traversal protection, and iOS bridge."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.devices.ios import IOSDeviceBridge
from app.main import create_app
from app.schemas.device import DeviceInfo, DevicePlatform


def test_browser_mode_serves_spa_and_assets(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><title>Xore SPA</title>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('xore-bundle');", encoding="utf-8")

    test_app = create_app(frontend_dist=dist_dir)
    client = TestClient(test_app)

    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "Xore SPA" in root_res.text

    # Client-side navigation route falls back to index.html
    spa_res = client.get("/agent/memories")
    assert spa_res.status_code == 200
    assert "Xore SPA" in spa_res.text

    asset_res = client.get("/assets/app.js")
    assert asset_res.status_code == 200
    assert "xore-bundle" in asset_res.text


def test_browser_mode_never_shadows_api_and_blocks_traversal(tmp_path: Path) -> None:
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP_SECRET_DO_NOT_LEAK", encoding="utf-8")

    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html>SPA</html>", encoding="utf-8")

    test_app = create_app(frontend_dist=dist_dir)
    client = TestClient(test_app)

    # Unknown API route must return 404 JSON, NEVER index.html
    api_404 = client.get("/api/v1/nonexistent-endpoint")
    assert api_404.status_code == 404
    assert "SPA" not in api_404.text

    # Path traversal attempts must never leak parent files
    for attempt in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%5csecret.txt"):
        res = client.get(attempt)
        assert "TOP_SECRET_DO_NOT_LEAK" not in res.text


def test_ios_device_bridge_environment_probe_and_platform_schema(monkeypatch) -> None:
    monkeypatch.delenv("XORE_IOS_WDA_URL", raising=False)
    dev = DeviceInfo(serial="c4afe37a")
    assert dev.platform == DevicePlatform.ANDROID

    ios_bridge = IOSDeviceBridge()
    diag = ios_bridge.check_environment()
    assert diag["platform"] == "ios"
    assert diag["wda_configured"] is False
    assert isinstance(diag["pymobiledevice3_installed"], bool)
    assert ios_bridge.list_devices() == []
