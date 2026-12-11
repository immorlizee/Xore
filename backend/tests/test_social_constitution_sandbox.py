"""Unit tests for Phase C Checkpoint C2: Workspace Sandbox & Layer 1 Account Constitution."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from app.schemas.social_ops import RateLimitAndQuietPolicy, SocialPlatform
from app.social_ops.constitution import (
    ConstitutionStore,
    build_default_constitution,
    build_system_prompt_prefix,
    check_rate_and_quiet_policy,
    compute_jitter_delay_seconds,
    import_character_card_v2,
    is_within_quiet_hours,
    validate_content_compliance,
)
from app.social_ops.memory_hub import LocalEmbeddedMemoryHub
from app.social_ops.tooling_bridge import ExternalToolingBridge
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox, SandboxSecurityError


def test_workspace_sandbox_isolation_and_read_only_guards(tmp_path: Path) -> None:
    sandbox = AccountWorkspaceSandbox(base_dir=tmp_path / "workspaces")
    root = sandbox.ensure_workspace("xhs_main_01")
    assert (root / "wiki" / "facts").is_dir()
    assert (root / "wiki" / "insights").is_dir()
    assert (root / "constitution").is_dir()

    # Path traversal and absolute path attempts must be blocked
    with pytest.raises(SandboxSecurityError):
        sandbox.resolve_safe_path("xhs_main_01", "../other_account/secret.md")
    with pytest.raises(SandboxSecurityError):
        sandbox.validate_account_id("../evil")

    # Agent can write to wiki/insights and drafts
    sandbox.write_text("xhs_main_01", "wiki/insights/topic.md", "# 洞察", actor="agent")
    assert sandbox.read_text("xhs_main_01", "wiki/insights/topic.md") == "# 洞察"

    # Agent is strictly forbidden from modifying constitution/ or wiki/facts/
    with pytest.raises(SandboxSecurityError):
        sandbox.write_text("xhs_main_01", "wiki/facts/price.md", "9.9包邮", actor="agent")
    with pytest.raises(SandboxSecurityError):
        sandbox.write_text("xhs_main_01", "constitution/constitution.json", "{}", actor="agent")

    # Human operator can update wiki/facts/
    sandbox.write_text(
        "xhs_main_01", "wiki/facts/price.md", "官方标价 299 元", actor="human_operator"
    )
    assert "299" in sandbox.read_text("xhs_main_01", "wiki/facts/price.md")

    # Dynamic exec is hard-disabled in background mode
    with pytest.raises(SandboxSecurityError):
        sandbox.execute_dynamic_code("xhs_main_01", "import os; os.system('whoami')")


def test_character_card_v2_import_and_compliance_validation(tmp_path: Path) -> None:
    card_v2 = {
        "spec": "chara_card_v2",
        "spec_version": "2.0",
        "data": {
            "name": "数码老张",
            "description": "十年二手数码买手\n只讲真话",
            "personality": "直爽\n严谨",
            "scenario": "闲鱼与小红书数码验机",
            "tags": ["二手手机", "验机避坑"],
            "mes_example": "<START>\n买家: 电池效率多少？\n数码老张: 实测89%，爱思截图在图3。",
            "post_history_instructions": "严禁夸张营销词汇",
        },
    }
    profile = import_character_card_v2(card_v2)
    assert profile.name == "数码老张"
    assert "十年二手数码买手" in profile.bio
    assert len(profile.message_examples) == 1
    assert profile.message_examples[0][1].user == "数码老张"

    sandbox = AccountWorkspaceSandbox(base_dir=tmp_path / "ws")
    store = ConstitutionStore(sandbox)
    const = store.load_or_create(
        "xhs_tech",
        display_name="数码老张",
        platform=SocialPlatform.XIAOHONGSHU,
        niche="二手数码",
    )
    assert const.version == 1

    updated = const.model_copy(
        update={
            "character": profile,
            "competitor_blacklist": ["某黑心店"],
            "custom_banned_words": ["清仓血亏"],
        }
    )
    saved = store.save_by_human("xhs_tech", updated)
    assert saved.version == 2

    prompt = build_system_prompt_prefix(saved, SocialPlatform.XIAOHONGSHU, scene="post")
    assert "数码老张" in prompt
    assert "某黑心店" in prompt

    bad_text = "作为一个AI，推荐这款全网第一的手机，比某黑心店强，私信加v领清仓血亏价！"
    violations = validate_content_compliance(saved, SocialPlatform.XIAOHONGSHU, bad_text)
    assert len(violations) >= 4

    clean_text = "实测这台 Redmi K30 Pro 屏幕无老化，日常备用非常稳，详细验机报告放图2了。"
    assert validate_content_compliance(saved, SocialPlatform.XIAOHONGSHU, clean_text) == []


def test_quiet_hours_rate_limits_and_jitter(tmp_path: Path) -> None:
    policy = RateLimitAndQuietPolicy(
        max_posts_per_day=2,
        max_replies_per_hour=5,
        quiet_hours_start="23:30",
        quiet_hours_end="07:30",
        jitter_min_seconds=4.0,
        jitter_max_seconds=12.0,
    )
    assert is_within_quiet_hours(policy, "23:45") is True
    assert is_within_quiet_hours(policy, "03:15") is True
    assert is_within_quiet_hours(policy, "08:00") is False

    ok_night, reason_night = check_rate_and_quiet_policy(
        policy, now_hhmm="01:20", action_kind="publish"
    )
    assert ok_night is False
    assert "夜间静默期" in reason_night

    ok_quota, reason_quota = check_rate_and_quiet_policy(
        policy, now_hhmm="10:30", action_kind="publish", posts_today=2
    )
    assert ok_quota is False
    assert "上限" in reason_quota

    ok_pass, _ = check_rate_and_quiet_policy(
        policy, now_hhmm="10:30", action_kind="publish", posts_today=1
    )
    assert ok_pass is True

    rng = random.Random(42)
    for _ in range(20):
        delay = compute_jitter_delay_seconds(policy, rng=rng)
        assert 4.0 <= delay <= 12.0

    # Extension slots & local memory hub smoke check
    sandbox = AccountWorkspaceSandbox(base_dir=tmp_path / "ws_ext")
    mem = LocalEmbeddedMemoryHub(storage_path=tmp_path / "mem.json")
    mem.add_memory("xhs_tech", "operator_pref", "不喜欢使用感叹号，偏好短句")
    hits = mem.search_memories("xhs_tech", "感叹号")
    assert len(hits) == 1

    ext_status = ExternalToolingBridge(sandbox, mem).get_status()
    assert ext_status.workspace_dynamic_exec_allowed is False
    assert len(ext_status.slots) == 4
    assert build_default_constitution("xy_01", "闲鱼掌柜", SocialPlatform.XIANYU).version == 1
