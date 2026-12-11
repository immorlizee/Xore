"""Account-level file workspace sandbox with read-only constitution/facts guard & no-exec lock."""

from __future__ import annotations

import re
from pathlib import Path

_DEFAULT_WORKSPACES_ROOT = Path(__file__).resolve().parents[2] / "data" / "workspaces"
_ACCOUNT_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")


class SandboxSecurityError(PermissionError):
    """Raised on path traversal, unauthorized read-only write, or dynamic code execution attempt."""


class AccountWorkspaceSandbox:
    """Enforces isolated per-account directory tree and strict actor write permissions."""

    SUBDIRS: tuple[str, ...] = (
        "sources",
        "wiki/facts",
        "wiki/insights",
        "drafts",
        "media",
        "exports",
        "constitution",
    )
    AGENT_READ_ONLY_PREFIXES: tuple[tuple[str, ...], ...] = (
        ("constitution",),
        ("wiki", "facts"),
    )

    def __init__(self, base_dir: Path | None = None) -> None:
        self._base_dir = (base_dir or _DEFAULT_WORKSPACES_ROOT).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    @property
    def dynamic_exec_allowed(self) -> bool:
        return False

    def get_dir(self, account_id: str, subdir: str) -> Path:
        """Returns the safe resolved subdirectory path inside the account's workspace."""
        root = self.ensure_workspace(account_id)
        target = (root / subdir).resolve()
        if not target.is_relative_to(root):
            raise SandboxSecurityError(f"目录路径越界: {subdir}")
        target.mkdir(parents=True, exist_ok=True)
        return target

    def ensure_safe_path(self, target_path: Path) -> None:
        """Validates that a path is relative to the workspaces base_dir."""
        resolved = target_path.resolve()
        if not resolved.is_relative_to(self._base_dir):
            raise SandboxSecurityError(f"安全沙箱越界拦截: {target_path}")

    @staticmethod
    def validate_account_id(account_id: str) -> str:
        cleaned = account_id.strip()
        if not _ACCOUNT_ID_PATTERN.fullmatch(cleaned):
            raise SandboxSecurityError(f"非法账号标识 '{account_id}'，禁止访问工作区沙箱。")
        return cleaned

    def account_root(self, account_id: str) -> Path:
        valid_id = self.validate_account_id(account_id)
        root = (self._base_dir / valid_id).resolve()
        if not root.is_relative_to(self._base_dir):
            raise SandboxSecurityError("账号工作区路径越界。")
        return root

    def ensure_workspace(self, account_id: str) -> Path:
        root = self.account_root(account_id)
        for sub in self.SUBDIRS:
            (root / sub).mkdir(parents=True, exist_ok=True)
        return root

    def resolve_safe_path(self, account_id: str, relative_path: str) -> Path:
        if not relative_path or not relative_path.strip():
            raise SandboxSecurityError("相对路径不能为空。")
        raw = Path(relative_path)
        if raw.is_absolute() or raw.drive:
            raise SandboxSecurityError(f"禁止使用绝对路径或盘符路径: {relative_path}")
        if ".." in raw.parts:
            raise SandboxSecurityError(f"检测到目录穿越尝试: {relative_path}")

        root = self.ensure_workspace(account_id)
        resolved = (root / raw).resolve()
        if not resolved.is_relative_to(root):
            raise SandboxSecurityError(f"目标路径越出账号沙箱边界: {relative_path}")
        return resolved

    def _is_agent_read_only_target(self, account_root: Path, target: Path) -> bool:
        rel_parts = target.relative_to(account_root).parts
        for prefix in self.AGENT_READ_ONLY_PREFIXES:
            if len(rel_parts) >= len(prefix) and rel_parts[: len(prefix)] == prefix:
                return True
        return False

    def write_text(
        self,
        account_id: str,
        relative_path: str,
        content: str,
        *,
        actor: str = "agent",
    ) -> Path:
        root = self.ensure_workspace(account_id)
        target = self.resolve_safe_path(account_id, relative_path)
        if actor != "human_operator" and self._is_agent_read_only_target(root, target):
            raise SandboxSecurityError(
                f"越权写入拦截：'{relative_path}' 属于账号宪法或只读事实库，对 Agent 严格只读。"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def read_text(self, account_id: str, relative_path: str) -> str:
        target = self.resolve_safe_path(account_id, relative_path)
        if not target.is_file():
            raise FileNotFoundError(f"沙箱内文件不存在: {relative_path}")
        return target.read_text(encoding="utf-8")

    def execute_dynamic_code(
        self,
        account_id: str,
        code: str,
        *,
        unattended_background: bool = True,
    ) -> None:
        self.validate_account_id(account_id)
        _ = (code, unattended_background)
        raise SandboxSecurityError(
            "安全铁律拦截：后台无人值守运行期严禁执行任意动态代码（exec/shell），以防间接提示词注入。"
        )
