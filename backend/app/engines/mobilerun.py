"""V1 MobilerunEngine implementation powered by mobilerun (DroidRun)."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.devices.adb import ADBManager
from app.engines.base import ControlEngine
from app.schemas.action import ActionEvent, ActionType, Bounds, Point, TaskRequest

_COORD_PAIR_RE = re.compile(r"\(\s*(\d+)\s*,\s*(\d+)\s*\)")
_BACKEND_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def _load_dotenv_if_present() -> None:
    """Load key=value pairs from backend/.env into os.environ without overriding existing vars."""
    if not _BACKEND_ENV_PATH.is_file():
        return
    try:
        for raw_line in _BACKEND_ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, val)
    except OSError:
        pass


def _detect_llm_env() -> dict[str, str | None]:
    """Detect configured LLM provider, model, api_base, and api_key from ai_config.json or env."""
    try:
        from app.api.ai_config import load_ai_config

        ai_cfg = load_ai_config()
        active = next(
            (p for p in ai_cfg.profiles if p.id == ai_cfg.active_primary_id and p.enabled),
            None,
        )
        local_no_key = bool(active and active.provider in {"self_hosted", "ollama"})
        has_auth = bool(active and (active.api_key.strip() or local_no_key))
        if active and active.base_url and has_auth:
            raw_prov = active.provider.strip()
            sdk_provider = (
                raw_prov
                if raw_prov in {"GoogleGenAI", "OpenAI", "OpenRouter", "Ollama", "OpenAILike"}
                else "OpenAILike"
            )
            return {
                "provider": sdk_provider,
                "display_name": active.name,
                "model": active.model,
                "api_base": active.base_url,
                "api_key": active.api_key.strip() or "EMPTY",
            }
    except Exception:
        pass

    _load_dotenv_if_present()
    provider = os.environ.get("XORE_LLM_PROVIDER")
    model = os.environ.get("XORE_LLM_MODEL")
    api_base = os.environ.get("XORE_LLM_API_BASE") or os.environ.get("OPENAI_API_BASE")
    api_key = os.environ.get("XORE_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")

    if provider:
        return {
            "provider": provider,
            "model": model or "qwen3.5",
            "api_base": api_base,
            "api_key": api_key,
        }
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return {
            "provider": "GoogleGenAI",
            "model": model or "gemini-2.5-flash",
            "api_base": None,
            "api_key": None,
        }
    if os.environ.get("OPENAI_API_KEY"):
        return {
            "provider": "OpenAI",
            "model": model or "gpt-4o-mini",
            "api_base": api_base,
            "api_key": api_key,
        }
    if os.environ.get("OPENROUTER_API_KEY"):
        return {
            "provider": "OpenRouter",
            "model": model or "google/gemini-2.5-flash",
            "api_base": None,
            "api_key": None,
        }
    if os.environ.get("OLLAMA_HOST"):
        return {
            "provider": "Ollama",
            "model": model or "qwen2.5:7b",
            "api_base": None,
            "api_key": None,
        }
    return {"provider": None, "model": None, "api_base": None, "api_key": None}


def _map_workflow_event(
    task_id: str,
    device_serial: str,
    step: int,
    ev: Any,
) -> ActionEvent | None:
    """Convert a mobilerun workflow event into a normalized Xore ActionEvent."""
    cls_name = type(ev).__name__
    now = datetime.now(UTC)

    if cls_name == "ResultEvent":
        success = bool(getattr(ev, "success", True))
        reason = str(getattr(ev, "reason", "") or ("任务已完成" if success else "任务未完成"))
        return ActionEvent(
            task_id=task_id,
            device_serial=device_serial,
            step=step,
            action_type=ActionType.DONE if success else ActionType.ERROR,
            description=reason,
            timestamp=now,
        )

    # Extract human-readable summary / thought / action text from event attributes
    text_parts: list[str] = []
    for attr in ("thought", "plan", "summary", "action", "description", "reason", "result"):
        val = getattr(ev, attr, None)
        if val:
            text_parts.append(str(val).strip())
    desc = " | ".join(p for p in text_parts if p) or cls_name

    # Infer action_type and optional coordinates/bounds from event fields or description
    lower = desc.lower()
    action_type = ActionType.THINK
    point: Point | None = None
    end_point: Point | None = None
    bounds: Bounds | None = None
    input_text: str | None = None

    coords = _COORD_PAIR_RE.findall(desc)
    if coords:
        point = Point(x=int(coords[0][0]), y=int(coords[0][1]))
        if len(coords) >= 2:
            end_point = Point(x=int(coords[1][0]), y=int(coords[1][1]))

    if "swipe" in lower or "scroll" in lower or (point and end_point):
        action_type = ActionType.SWIPE
    elif "long_press" in lower or "long press" in lower:
        action_type = ActionType.LONG_PRESS
    elif "tap" in lower or "click" in lower or point is not None:
        action_type = ActionType.CLICK
    elif "type" in lower or "input" in lower or "text" in lower:
        action_type = ActionType.INPUT
        input_text = str(getattr(ev, "text", "") or "") or None
    elif "key" in lower or "back" in lower or "home" in lower:
        action_type = ActionType.KEYEVENT
    elif "wait" in lower:
        action_type = ActionType.WAIT

    raw_bounds = getattr(ev, "bounds", None)
    if isinstance(raw_bounds, (list, tuple)) and len(raw_bounds) == 4:
        bounds = Bounds(
            x1=int(raw_bounds[0]),
            y1=int(raw_bounds[1]),
            x2=int(raw_bounds[2]),
            y2=int(raw_bounds[3]),
        )

    return ActionEvent(
        task_id=task_id,
        device_serial=device_serial,
        step=step,
        action_type=action_type,
        description=desc[:400],
        point=point,
        end_point=end_point,
        bounds=bounds,
        text=input_text,
        timestamp=now,
    )


class MobilerunEngine(ControlEngine):
    """Mobilerun (DroidRun / Portal) control engine adapter for V1."""

    name = "mobilerun"

    def __init__(self, adb: ADBManager | None = None) -> None:
        self._adb = adb or ADBManager()
        self._stopped_tasks: set[str] = set()
        self._active_agents: dict[str, Any] = {}

    async def check_ready(self, device_serial: str) -> tuple[bool, str]:
        portal = await asyncio.to_thread(self._adb.check_portal_status, device_serial)
        if not portal.installed:
            return False, "Mobilerun Portal App 未安装，请先在目标设备安装 Portal。"
        if not portal.accessibility_enabled:
            return False, "Mobilerun Portal 无障碍服务未开启，请在手机无障碍设置中启用。"
        return True, "Mobilerun Portal 已就绪且无障碍服务已开启。"

    async def run_task(self, task_id: str, request: TaskRequest) -> AsyncIterator[ActionEvent]:
        step = 0
        if task_id in self._stopped_tasks:
            self._stopped_tasks.discard(task_id)
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=step,
                action_type=ActionType.DONE,
                description="收到急停指令，已终止 Mobilerun 任务。",
                timestamp=datetime.now(UTC),
            )
            return

        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=step,
            action_type=ActionType.THINK,
            description=f"正在检查设备 {request.device_serial} 的 Portal 与模型配置...",
            timestamp=datetime.now(UTC),
        )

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

        llm_cfg = _detect_llm_env()
        provider = llm_cfg["provider"]
        model = llm_cfg["model"]
        if not provider:
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=step + 1,
                action_type=ActionType.ERROR,
                description=(
                    "未检测到 LLM 配置，请在 backend/.env 或环境变量中设置 "
                    "XORE_LLM_PROVIDER / GEMINI_API_KEY / OPENAI_API_KEY 后重试。"
                ),
                timestamp=datetime.now(UTC),
            )
            return

        try:
            from mobilerun import AgentConfig, DeviceConfig, LLMProfile, MobileAgent, MobileConfig
        except ImportError as exc:
            yield ActionEvent(
                task_id=task_id,
                device_serial=request.device_serial,
                step=step + 1,
                action_type=ActionType.ERROR,
                description=f"后端未安装 mobilerun 依赖: {exc}",
                timestamp=datetime.now(UTC),
            )
            return

        profile_kwargs: dict[str, Any] = {}
        if llm_cfg["api_key"]:
            profile_kwargs["api_key"] = llm_cfg["api_key"]
        if provider == "OpenAILike":
            profile_kwargs["is_chat_model"] = True

        llm_profile = LLMProfile(
            provider=provider,
            model=model or "qwen3.5",
            api_base=llm_cfg["api_base"],
            kwargs=profile_kwargs,
        )
        profile_keys = (
            "default",
            "manager",
            "executor",
            "fast_agent",
            "app_opener",
            "structured_output",
        )
        after_sleep = float(os.environ.get("XORE_AFTER_SLEEP_ACTION", "0.2"))
        wait_stable = float(os.environ.get("XORE_WAIT_STABLE_UI", "0.1"))
        config = MobileConfig(
            agent=AgentConfig(
                max_steps=request.max_steps,
                after_sleep_action=after_sleep,
                wait_for_stable_ui=wait_stable,
            ),
            device=DeviceConfig(serial=request.device_serial),
            llm_profiles={k: llm_profile for k in profile_keys},
        )
        effective_goal = request.prompt_override or request.instruction
        agent = MobileAgent(goal=effective_goal, config=config)
        self._active_agents[task_id] = agent

        step += 1
        yield ActionEvent(
            task_id=task_id,
            device_serial=request.device_serial,
            step=step,
            action_type=ActionType.THINK,
            description=f"已启动 Mobilerun ({provider}/{llm_profile.model})：{request.instruction}",
            timestamp=datetime.now(UTC),
        )

        handler = agent.run()
        try:
            async for wf_event in handler.stream_events():
                if task_id in self._stopped_tasks:
                    await handler.cancel_run()
                    yield ActionEvent(
                        task_id=task_id,
                        device_serial=request.device_serial,
                        step=step + 1,
                        action_type=ActionType.DONE,
                        description="收到急停指令，已终止 Mobilerun 任务。",
                        timestamp=datetime.now(UTC),
                    )
                    return

                mapped = _map_workflow_event(task_id, request.device_serial, step + 1, wf_event)
                if mapped is not None:
                    step += 1
                    yield mapped

            # Ensure final workflow result is awaited
            result = await handler
            if result is not None and task_id not in self._stopped_tasks:
                # TODO(V2-Memory): 任务成功（ResultEvent.success=True）后，将关键操作序列
                # 与目标控件特征写入本地操作记忆库，供后续同类指令复用。
                final_event = _map_workflow_event(task_id, request.device_serial, step + 1, result)
                if final_event is not None:
                    yield final_event
        finally:
            self._active_agents.pop(task_id, None)
            self._stopped_tasks.discard(task_id)

    async def stop_task(self, task_id: str) -> bool:
        self._stopped_tasks.add(task_id)
        return True

    async def send_hint(self, task_id: str, hint: str) -> bool:
        """Inject a live human hint into the running Mobilerun MobileAgent."""
        agent = self._active_agents.get(task_id)
        if agent is None or not hasattr(agent, "send_user_message"):
            return False
        agent.send_user_message(hint)
        return True
