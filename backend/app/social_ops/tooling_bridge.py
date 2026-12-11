"""Three-channel External Tooling Bridge & MemoryHub extension status registry (Phase C base)."""

from __future__ import annotations

from app.schemas.social_ops import ExtensionSlotInfo, ExtensionsStatusResponse
from app.social_ops.memory_hub import LocalEmbeddedMemoryHub
from app.social_ops.workspace_sandbox import AccountWorkspaceSandbox


class ExternalToolingBridge:
    """Exposes unified contracts for MCP Client, Desktop Creative Adapters, and Mobile Chaining."""

    def __init__(
        self,
        sandbox: AccountWorkspaceSandbox,
        memory_hub: LocalEmbeddedMemoryHub | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._memory_hub = memory_hub or LocalEmbeddedMemoryHub()

    def get_status(self) -> ExtensionsStatusResponse:
        mem0_pkg = self._memory_hub.is_mem0_installed()
        slots = [
            ExtensionSlotInfo(
                slot_key="memory_hub",
                name="个体互动与运营偏好记忆中枢 (MemoryHub)",
                category="memory",
                ready=True,
                provider=(
                    "Mem0 Embedded" if mem0_pkg else "LocalEmbeddedMemoryHub (Mem0 插槽已预留)"
                ),
                detail=(
                    "已检测到 mem0 SDK，可启用本地嵌入式记忆"
                    if mem0_pkg
                    else "Phase C 本地 JSON 记忆契约已就绪，Phase E 平滑挂载开源 Mem0 嵌入式模式"
                ),
            ),
            ExtensionSlotInfo(
                slot_key="mcp_client_host",
                name="标准 MCP Client 扩展槽",
                category="mcp",
                ready=True,
                provider="MCP Host Slot (Reserved)",
                detail=(
                    "支持在 Phase E 按需挂载 Canva / Figma / 飞书文档 / FFmpeg / TTS "
                    "等开源 MCP Server"
                ),
            ),
            ExtensionSlotInfo(
                slot_key="desktop_creative_adapters",
                name="PC 桌面创作适配器（剪映草稿 / 小红书卡片渲染）",
                category="desktop_adapter",
                ready=True,
                provider="HTML 3:4 Card & Jianying Draft Slot",
                detail=(
                    "契约已就绪，输出严格限定于账号沙箱 media/ 与 exports/ 目录，禁任意动态 exec"
                ),
            ),
            ExtensionSlotInfo(
                slot_key="mobile_tool_chaining",
                name="手机辅助工具 App 跨应用接力编排",
                category="mobile_chain",
                ready=True,
                provider="TransportAdapter App-Chain Slot",
                detail="支持醒图 / 剪映移动端导出至系统相册后接力切入小红书 / 抖音预存草稿",
            ),
        ]
        return ExtensionsStatusResponse(
            workspace_dynamic_exec_allowed=self._sandbox.dynamic_exec_allowed,
            slots=slots,
        )
