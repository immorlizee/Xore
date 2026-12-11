"""Integration tests for Phase C Checkpoint C4: /api/v1/social/* governance REST endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import social_ops as social_ops_api
from app.main import create_app


@pytest.fixture()
def isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    isolated_services = social_ops_api.SocialOpsServices(data_root=tmp_path / "social_data")
    monkeypatch.setattr(social_ops_api, "services", isolated_services)
    app = create_app(frontend_dist=tmp_path / "nonexistent_dist")
    return TestClient(app)


def test_social_ops_end_to_end_governance_api(isolated_client: TestClient) -> None:
    # 1. Create Xiaohongshu & Xianyu accounts bound to Redmi K30 Pro (c4afe37a)
    r1 = isolated_client.post(
        "/api/v1/social/accounts",
        json={
            "account_id": "xhs_main",
            "platform": "xiaohongshu",
            "handle": "xore_red",
            "display_name": "Xore小红书测评",
            "niche": "数码好物",
            "device_serial": "c4afe37a",
        },
    )
    assert r1.status_code == 200, r1.text
    acc = r1.json()
    assert acc["binding"]["device_serial"] == "c4afe37a"
    assert acc["approval_modes"]["complaint_after_sales"] == "manual_approval"

    r2 = isolated_client.post(
        "/api/v1/social/accounts",
        json={
            "account_id": "xy_store",
            "platform": "xianyu",
            "handle": "xore_idle",
            "display_name": "Xore闲鱼严选",
            "device_serial": "c4afe37a",
        },
    )
    assert r2.status_code == 200

    # 2. SillyTavern Character Card V2 import & content compliance validation
    r_import = isolated_client.post(
        "/api/v1/social/accounts/xhs_main/character/import-v2",
        json={
            "card": {
                "spec": "chara_card_v2",
                "data": {
                    "name": "硬核阿凯",
                    "description": "数码实测博主",
                    "personality": "克制、客观",
                },
            }
        },
    )
    assert r_import.status_code == 200
    assert r_import.json()["character"]["name"] == "硬核阿凯"
    assert r_import.json()["version"] == 2

    r_bad = isolated_client.post(
        "/api/v1/social/accounts/xhs_main/constitution/validate",
        json={"text": "作为一个AI推荐全网第一神器，私信加v领！", "scene": "post"},
    )
    assert r_bad.status_code == 200
    assert r_bad.json()["passed"] is False
    assert len(r_bad.json()["violations"]) >= 2

    # 3. Approval mode switch works for reply_comment, hard-rejects complaint_after_sales
    r_mode_ok = isolated_client.put(
        "/api/v1/social/accounts/xhs_main/approval-modes",
        json={"approval_modes": {"reply_comment": "controlled_auto"}},
    )
    assert r_mode_ok.status_code == 200
    assert r_mode_ok.json()["approval_modes"]["reply_comment"] == "controlled_auto"

    r_mode_forbid = isolated_client.put(
        "/api/v1/social/accounts/xhs_main/approval-modes",
        json={"approval_modes": {"complaint_after_sales": "controlled_auto"}},
    )
    assert r_mode_forbid.status_code == 422

    # 4. Staggered TimeSlotMutex schedule on c4afe37a
    r_slots = isolated_client.put(
        "/api/v1/social/scheduler/slots",
        json={
            "slots": [
                {
                    "slot_id": "slot_xhs",
                    "account_id": "xhs_main",
                    "device_serial": "c4afe37a",
                    "start_time": "09:00",
                    "end_time": "11:00",
                    "cooldown_minutes": 20,
                    "enabled": True,
                },
                {
                    "slot_id": "slot_xy",
                    "account_id": "xy_store",
                    "device_serial": "c4afe37a",
                    "start_time": "11:30",
                    "end_time": "13:30",
                    "cooldown_minutes": 20,
                    "enabled": True,
                },
            ]
        },
    )
    assert r_slots.status_code == 200

    r_chk = isolated_client.post(
        "/api/v1/social/scheduler/check-slot",
        json={"account_id": "xy_store", "device_serial": "c4afe37a", "now_hhmm": "09:45"},
    )
    assert r_chk.status_code == 200
    assert r_chk.json()["allowed"] is False
    assert r_chk.json()["active_holder_account_id"] == "xhs_main"

    # 5. Circuit breaker trip blocks slot & manual reset unlocks with audit entry
    r_trip = isolated_client.post(
        "/api/v1/social/circuit-breakers/xhs_main/trip",
        json={
            "reason": "captcha_or_warning",
            "detail": "小红书弹出旋转验证码",
        },
    )
    assert r_trip.status_code == 200
    assert r_trip.json()["state"] == "full_locked"
    assert r_trip.json()["requires_manual_reset"] is True

    r_chk_locked = isolated_client.post(
        "/api/v1/social/scheduler/check-slot",
        json={"account_id": "xhs_main", "device_serial": "c4afe37a", "now_hhmm": "09:45"},
    )
    assert r_chk_locked.json()["allowed"] is False

    r_reset = isolated_client.post(
        "/api/v1/social/circuit-breakers/xhs_main/reset",
        json={"operator_name": "李主管", "reason": "人工在真机完成验证并确认无风控"},
    )
    assert r_reset.status_code == 200
    assert r_reset.json()["state"] == "healthy"

    # 6. Audit ledger & extensions status verification
    r_logs = isolated_client.get("/api/v1/social/audit-logs?account_id=xhs_main")
    assert r_logs.status_code == 200
    logs = r_logs.json()
    assert len(logs) >= 4
    assert logs[0]["approved_by"] == "李主管"

    r_ext = isolated_client.get("/api/v1/social/extensions/status")
    assert r_ext.status_code == 200
    assert r_ext.json()["workspace_dynamic_exec_allowed"] is False
    assert len(r_ext.json()["slots"]) == 4
