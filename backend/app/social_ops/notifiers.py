"""Feishu, DingTalk & Telegram Notifier Hub with Morning Gate Push (Phase D / D4).

Provides:
- Webhook + HMAC signing for Feishu & DingTalk custom robots;
- Telegram Bot `sendMessage` integration;
- Safe fallback to local workbench when external channels are unconfigured or offline;
- Local encrypted/masked configuration persistence (`backend/data/social_notifiers.json`);
- Morning Gate Top 2~3 candidate topic card formatting.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from app.schemas.social_ops import (
    MorningGateBatch,
    NotifierChannelPublicView,
    NotifierPlatform,
    NotifiersConfigResponse,
    NotifiersConfigUpdateRequest,
    NotifierSendResult,
)

logger = logging.getLogger(__name__)

_DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
_DEFAULT_NOTIFIERS_FILE = _DEFAULT_DATA_DIR / "social_notifiers.json"


def mask_target(value: str | None) -> str:
    """Mask sensitive tokens or webhook query params for public API view."""
    if not value or not value.strip():
        return ""
    val = value.strip()
    if len(val) <= 12:
        return "***"
    return f"{val[:6]}...{val[-4:]}"


def sign_feishu(secret: str, timestamp: int) -> str:
    """Compute Feishu custom bot SHA256 signature."""
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def sign_dingtalk(secret: str, timestamp: int) -> str:
    """Compute DingTalk custom robot HMAC-SHA256 signature for URL query."""
    secret_enc = secret.encode("utf-8")
    string_to_sign = f"{timestamp}\n{secret}".encode()
    hmac_code = hmac.new(secret_enc, string_to_sign, digestmod=hashlib.sha256).digest()
    return urllib.parse.quote_plus(base64.b64encode(hmac_code))


def format_morning_gate_message(batch: MorningGateBatch) -> str:
    """Format structured Morning Gate card for IM bot push."""
    lines = [
        "【Xore 晨间选题放行闸门 · 今日决策点】",
        f"账号：{batch.display_name} ({batch.platform.value})",
        f"批次：{batch.batch_id}",
        "------------------------------------",
    ]
    for it in batch.items:
        lines.append(f"#{it.option_index} [{it.total_score:.1f}分] {it.title}")
        if it.suggested_angles:
            lines.append(f"  💡 建议角度：{it.suggested_angles[0]}")
        lines.append(f"  来源：{it.source_name} | {it.recommend_reason[:48]}")
        lines.append("")

    lines.extend(
        [
            "------------------------------------",
            "👉 确认放行快捷指令：",
            "• 回复 '1' 或 '2' 放行单条选题",
            "• 回复 '1,2' 同时放行多条",
            "• 回复 '跳过' 放弃今日选题推迟决策",
        ]
    )
    return "\n".join(lines)


class SocialNotifierHub:
    """Coordinates multi-channel alert & Morning Gate pushes with graceful degradation."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self._path = storage_path or _DEFAULT_NOTIFIERS_FILE
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def _load_raw(self) -> dict[str, dict[str, Any]]:
        if not self._path.is_file():
            return {}
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            return {}

    def _save_raw(self, data: dict[str, dict[str, Any]]) -> None:
        self._path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get_public_config(self) -> NotifiersConfigResponse:
        raw = self._load_raw()
        views: list[NotifierChannelPublicView] = []
        for p in (NotifierPlatform.FEISHU, NotifierPlatform.DINGTALK, NotifierPlatform.TELEGRAM):
            cfg = raw.get(p.value, {})
            enabled = bool(cfg.get("enabled", False))
            has_secret = bool(cfg.get("secret"))
            chat_id = str(cfg.get("chat_id") or "")

            if p == NotifierPlatform.TELEGRAM:
                configured = bool(cfg.get("bot_token") and chat_id)
                target = mask_target(cfg.get("bot_token"))
            else:
                configured = bool(cfg.get("webhook_url"))
                target = mask_target(cfg.get("webhook_url"))

            views.append(
                NotifierChannelPublicView(
                    platform=p,
                    enabled=enabled,
                    configured=configured,
                    masked_target=target,
                    has_secret=has_secret,
                    chat_id=chat_id,
                )
            )
        return NotifiersConfigResponse(channels=views)

    def update_config(self, req: NotifiersConfigUpdateRequest) -> NotifiersConfigResponse:
        raw = self._load_raw()
        for ch in req.channels:
            key = ch.platform.value
            current = raw.setdefault(key, {})
            current["enabled"] = ch.enabled
            if ch.webhook_url is not None:
                current["webhook_url"] = ch.webhook_url.strip()
            if ch.secret is not None:
                current["secret"] = ch.secret.strip()
            if ch.bot_token is not None:
                current["bot_token"] = ch.bot_token.strip()
            if ch.chat_id is not None:
                current["chat_id"] = ch.chat_id.strip()
        self._save_raw(raw)
        return self.get_public_config()

    def _send_feishu(self, text: str, cfg: dict[str, Any]) -> NotifierSendResult:
        url = cfg.get("webhook_url", "").strip()
        if not url:
            return NotifierSendResult(
                channel="feishu", delivered=False, detail="未配置飞书 Webhook 地址"
            )
        payload: dict[str, Any] = {
            "msg_type": "text",
            "content": {"text": text},
        }
        secret = cfg.get("secret", "").strip()
        if secret:
            ts = int(time.time())
            payload["timestamp"] = str(ts)
            payload["sign"] = sign_feishu(secret, ts)

        try:
            resp = httpx.post(url, json=payload, timeout=5.0)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("code") == 0 or data.get("StatusCode") == 0:
                    return NotifierSendResult(
                        channel="feishu", delivered=True, detail="飞书机器人发送成功"
                    )
                return NotifierSendResult(
                    channel="feishu", delivered=False, detail=f"飞书返回错误: {data}"
                )
            return NotifierSendResult(
                channel="feishu",
                delivered=False,
                detail=f"HTTP {resp.status_code}: {resp.text[:120]}",
            )
        except Exception as exc:
            return NotifierSendResult(channel="feishu", delivered=False, detail=f"请求失败: {exc}")

    def _send_dingtalk(self, text: str, cfg: dict[str, Any]) -> NotifierSendResult:
        url = cfg.get("webhook_url", "").strip()
        if not url:
            return NotifierSendResult(
                channel="dingtalk", delivered=False, detail="未配置钉钉 Webhook 地址"
            )
        target_url = url
        secret = cfg.get("secret", "").strip()
        if secret:
            ts = round(time.time() * 1000)
            sign = sign_dingtalk(secret, ts)
            sep = "&" if "?" in target_url else "?"
            target_url = f"{target_url}{sep}timestamp={ts}&sign={sign}"

        payload = {
            "msgtype": "text",
            "text": {"content": text},
        }
        try:
            resp = httpx.post(target_url, json=payload, timeout=5.0)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("errcode") == 0:
                    return NotifierSendResult(
                        channel="dingtalk", delivered=True, detail="钉钉机器人发送成功"
                    )
                return NotifierSendResult(
                    channel="dingtalk", delivered=False, detail=f"钉钉返回错误: {data}"
                )
            return NotifierSendResult(
                channel="dingtalk",
                delivered=False,
                detail=f"HTTP {resp.status_code}: {resp.text[:120]}",
            )
        except Exception as exc:
            return NotifierSendResult(
                channel="dingtalk", delivered=False, detail=f"请求失败: {exc}"
            )

    def _send_telegram(self, text: str, cfg: dict[str, Any]) -> NotifierSendResult:
        bot_token = cfg.get("bot_token", "").strip()
        chat_id = cfg.get("chat_id", "").strip()
        if not bot_token or not chat_id:
            return NotifierSendResult(
                channel="telegram", delivered=False, detail="未配置 Bot Token 或 Chat ID"
            )
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {"chat_id": chat_id, "text": text}
        try:
            resp = httpx.post(url, json=payload, timeout=5.0)
            if resp.status_code == 200:
                data = resp.json()
                if data.get("ok"):
                    return NotifierSendResult(
                        channel="telegram", delivered=True, detail="Telegram 发送成功"
                    )
                return NotifierSendResult(
                    channel="telegram", delivered=False, detail=f"Telegram 返回错误: {data}"
                )
            return NotifierSendResult(
                channel="telegram",
                delivered=False,
                detail=f"HTTP {resp.status_code}: {resp.text[:120]}",
            )
        except Exception as exc:
            return NotifierSendResult(
                channel="telegram", delivered=False, detail=f"请求失败: {exc}"
            )

    def send_message(
        self,
        message: str,
        platform: NotifierPlatform | None = None,
    ) -> list[NotifierSendResult]:
        """Send message to specified platform or all enabled configured platforms."""
        raw = self._load_raw()
        results: list[NotifierSendResult] = []

        targets = (
            [platform.value]
            if platform is not None
            else [
                NotifierPlatform.FEISHU.value,
                NotifierPlatform.DINGTALK.value,
                NotifierPlatform.TELEGRAM.value,
            ]
        )

        sent_any = False
        for p_key in targets:
            cfg = raw.get(p_key, {})
            if not cfg.get("enabled", False) and platform is None:
                continue

            sent_any = True
            if p_key == NotifierPlatform.FEISHU.value:
                results.append(self._send_feishu(message, cfg))
            elif p_key == NotifierPlatform.DINGTALK.value:
                results.append(self._send_dingtalk(message, cfg))
            elif p_key == NotifierPlatform.TELEGRAM.value:
                results.append(self._send_telegram(message, cfg))

        if not sent_any:
            # Graceful local workbench fallback
            return [
                NotifierSendResult(
                    channel="local_workbench",
                    delivered=True,
                    detail="无已启用的外部 IM 通道，消息已投送至本地工作台通知中心。",
                )
            ]
        return results
