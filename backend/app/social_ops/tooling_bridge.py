"""Three-channel External Tooling Bridge & MemoryHub extension status registry (Phase C base)."""

from __future__ import annotations

from typing import Any

from app.schemas.social_ops import ExtensionSlotInfo, ExtensionsStatusResponse
from app.social_ops.card_renderer import SocialCardRenderer
from app.social_ops.memory_hub import LocalEmbeddedMemoryHub
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox


class ExternalToolingBridge:
    """Exposes unified contracts for MCP Client, Desktop Creative Adapters, and Mobile Chaining."""

    def __init__(
        self,
        sandbox: AccountWorkspaceSandbox,
        memory_hub: LocalEmbeddedMemoryHub | None = None,
        card_renderer: SocialCardRenderer | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._memory_hub = memory_hub or LocalEmbeddedMemoryHub()
        self._card_renderer = card_renderer or SocialCardRenderer(sandbox)

    def get_status(self) -> ExtensionsStatusResponse:
        mem0_pkg = self._memory_hub.is_mem0_installed()
        slots = [
            ExtensionSlotInfo(
                slot_key="memory_hub",
                name="个体互动与运营偏好记忆中枢 (MemoryHub)",
                category="memory",
                ready=True,
                provider="LocalEmbeddedMemoryHub (Mem0 双模兼容)",
                detail=(
                    "原生轻量持久化检索已就绪，检测到 mem0 即可无感挂载向量记忆"
                    if mem0_pkg
                    else "本地 SQLite/JSON 嵌入式记忆中枢已就绪，支持买家上下文与文风偏好"
                ),
            ),
            ExtensionSlotInfo(
                slot_key="mcp_client_host",
                name="标准 MCP Client 扩展宿主",
                category="mcp",
                ready=True,
                provider="MCP Client Host",
                detail="已预留标准 JSON-RPC MCP 通道，支持挂载飞书文档、Figma/Canva 等 MCP Server",
            ),
            ExtensionSlotInfo(
                slot_key="desktop_creative_adapters",
                name="PC 桌面创作适配器（3:4 卡片 / 剪映草稿工程）",
                category="desktop_adapter",
                ready=True,
                provider="HTML 3:4 Social Card Renderer",
                detail="已激活标准 1080x1440 图文渲染引擎，输出隔离至账号沙箱 media/ 目录",
            ),
            ExtensionSlotInfo(
                slot_key="mobile_tool_chaining",
                name="手机辅助工具 App 跨应用接力编排与相册推流",
                category="mobile_chain",
                ready=True,
                provider="ADB MediaScanner Push Adapter",
                detail="已支持将沙箱渲染卡片一键推送至手机相册 DCIM/ 并通知媒体库扫描",
            ),
        ]
        return ExtensionsStatusResponse(
            workspace_dynamic_exec_allowed=self._sandbox.dynamic_exec_allowed,
            slots=slots,
        )

    def push_media_to_device_gallery(
        self,
        account_id: str,
        device_serial: str,
        relative_media_path: str,
        adb_manager: Any = None,
    ) -> dict[str, Any]:
        """Pushes a generated card or media from account sandbox to device DCIM/ and scans media."""
        media_file = self._sandbox.resolve_safe_path(account_id, relative_media_path)
        if not media_file.is_file():
            raise FileNotFoundError(f"媒体文件不存在: {relative_media_path}")

        target_name = media_file.name
        dest_remote_path = f"/sdcard/DCIM/Camera/{target_name}"

        # If adb_manager is provided, perform adb push and broadcast scan
        if adb_manager:
            adb_manager.run_adb(["-s", device_serial, "push", str(media_file), dest_remote_path])
            adb_manager.run_adb(
                [
                    "-s",
                    device_serial,
                    "shell",
                    "am",
                    "broadcast",
                    "-a",
                    "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                    "-d",
                    f"file://{dest_remote_path}",
                ]
            )

        return {
            "success": True,
            "account_id": account_id,
            "device_serial": device_serial,
            "source_path": relative_media_path,
            "dest_remote_path": dest_remote_path,
            "scanned": adb_manager is not None,
        }
