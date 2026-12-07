"""Tailscale virtual networking config store and CLI status inspector (3A soft-degrade)."""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from app.schemas.network import (
    TailscaleAuthMode,
    TailscaleConfig,
    TailscalePeerInfo,
    TailscaleStatus,
)

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "data" / "network_config.json"
_TAILSCALE_CGNAT_V4 = ipaddress.ip_network("100.64.0.0/10")
_TAILSCALE_ULA_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
_RFC1918_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)


def strip_ipv6_brackets(host: str) -> str:
    cleaned = host.strip()
    if cleaned.startswith("[") and cleaned.endswith("]"):
        return cleaned[1:-1]
    return cleaned


def is_tailscale_ip(host: str) -> bool:
    """Return True if `host` belongs to Tailscale CGNAT (100.64.0.0/10), ULA IPv6, or MagicDNS."""
    cleaned = strip_ipv6_brackets(host)
    if not cleaned:
        return False
    if cleaned.lower().endswith(".ts.net"):
        return True
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv4Address):
        return addr in _TAILSCALE_CGNAT_V4
    return addr in _TAILSCALE_ULA_V6


def is_private_lan_ipv4(host: str) -> bool:
    """Return True if `host` is a direct RFC1918 private LAN IPv4 address (excluding Tailscale)."""
    cleaned = strip_ipv6_brackets(host)
    try:
        addr = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    if not isinstance(addr, ipaddress.IPv4Address):
        return False
    if addr in _TAILSCALE_CGNAT_V4 or addr.is_loopback or addr.is_link_local:
        return False
    return any(addr in net for net in _RFC1918_NETS)


def extract_host_from_endpoint(endpoint: str) -> str | None:
    """Extract host portion from `ip:port` or `[ipv6]:port`."""
    raw = endpoint.strip()
    if not raw:
        return None
    if raw.startswith("["):
        end_bracket = raw.find("]")
        if end_bracket != -1:
            return raw[1:end_bracket]
        return None
    if raw.count(":") == 1:
        host, _ = raw.rsplit(":", 1)
        return host.strip() or None
    return None


class TailscaleManager:
    """Manages persistent `TailscaleConfig` and non-blocking `tailscale status --json` probes."""

    def __init__(self, config_path: Path | None = None, timeout: float = 3.0) -> None:
        self._explicit_path = config_path
        self._timeout = timeout

    @property
    def config_path(self) -> Path:
        if self._explicit_path is not None:
            return self._explicit_path
        env_path = os.environ.get("XORE_NETWORK_CONFIG_PATH")
        if env_path:
            return Path(env_path)
        return _DEFAULT_CONFIG_PATH

    def get_config(self) -> TailscaleConfig:
        path = self.config_path
        if not path.is_file():
            return TailscaleConfig()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                payload = raw.get("tailscale", raw)
                if isinstance(payload, dict):
                    return TailscaleConfig.model_validate(payload)
        except Exception:
            pass
        return TailscaleConfig()

    def update_config(self, config: TailscaleConfig) -> TailscaleConfig:
        validated = TailscaleConfig.model_validate(config.model_dump())
        path = self.config_path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".json.tmp")
        payload_json = json.dumps(
            {"tailscale": validated.model_dump(mode="json")},
            indent=2,
            ensure_ascii=False,
        )
        tmp_path.write_text(payload_json, encoding="utf-8")
        tmp_path.replace(path)
        return validated

    def resolve_cli_path(self, config: TailscaleConfig | None = None) -> str | None:
        cfg = config or self.get_config()
        candidates: list[str] = []
        if cfg.cli_path:
            candidates.append(cfg.cli_path)
        env_cli = os.environ.get("XORE_TAILSCALE_CLI")
        if env_cli:
            candidates.append(env_cli)

        for cand in candidates:
            resolved = shutil.which(cand)
            if resolved:
                return resolved
            if Path(cand).is_file():
                return str(Path(cand))

        from_path = shutil.which("tailscale")
        if from_path:
            return from_path

        win_default = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            / "Tailscale"
            / "tailscale.exe"
        )
        if win_default.is_file():
            return str(win_default)
        return None

    @staticmethod
    def _recommend_peer_adb_target(
        tailscale_ips: list[str],
        cur_addr: str | None,
        config: TailscaleConfig,
    ) -> str | None:
        port = config.default_adb_port
        if config.prefer_lan_direct and cur_addr:
            cur_host = extract_host_from_endpoint(cur_addr)
            if cur_host and is_private_lan_ipv4(cur_host):
                return f"{cur_host}:{port}"

        if not config.adb_over_tailscale:
            return None

        # Prefer IPv4 Tailscale address (100.x.y.z) for broad ADB compatibility
        for ip in tailscale_ips:
            try:
                parsed = ipaddress.ip_address(strip_ipv6_brackets(ip))
                if isinstance(parsed, ipaddress.IPv4Address):
                    return f"{parsed}:{port}"
            except ValueError:
                continue

        for ip in tailscale_ips:
            try:
                parsed = ipaddress.ip_address(strip_ipv6_brackets(ip))
                if isinstance(parsed, ipaddress.IPv6Address):
                    return f"[{parsed}]:{port}"
            except ValueError:
                continue
        return None

    @classmethod
    def parse_status_json(
        cls,
        data: dict[str, Any],
        config: TailscaleConfig,
        cli_installed: bool = True,
    ) -> TailscaleStatus:
        backend_state = str(data.get("BackendState") or "Unknown")
        self_node = data.get("Self") if isinstance(data.get("Self"), dict) else {}
        self_hostname = str(self_node.get("HostName") or "").strip() or None
        raw_ips = data.get("TailscaleIPs") or self_node.get("TailscaleIPs") or []
        self_ips = [str(ip) for ip in raw_ips if ip]
        auth_url = str(data.get("AuthURL") or "").strip() or None
        raw_health = data.get("Health") if isinstance(data.get("Health"), list) else []
        health_warnings = [str(item) for item in raw_health if item]

        if config.auth_mode == TailscaleAuthMode.EMBEDDED_TSNET:
            health_warnings.append(
                "当前架构采用纯 Python 实现（无 Go tsnet 二进制依赖），"
                "已自动复用系统 Tailscale CLI 状态。"
            )

        peers: list[TailscalePeerInfo] = []
        raw_peers = data.get("Peer")
        if isinstance(raw_peers, dict):
            for peer_obj in raw_peers.values():
                if not isinstance(peer_obj, dict):
                    continue
                dns_raw = str(peer_obj.get("DNSName") or "").strip().rstrip(".")
                dns_short = dns_raw.split(".")[0] if dns_raw else ""
                raw_hostname = str(peer_obj.get("HostName") or "").strip()
                if raw_hostname.lower() in ("", "localhost") and dns_short:
                    hostname = dns_short
                else:
                    hostname = raw_hostname or dns_short or "tailscale-peer"
                peer_os = str(peer_obj.get("OS") or "").strip() or None
                ts_ips = [str(ip) for ip in (peer_obj.get("TailscaleIPs") or []) if ip]
                cur_addr = str(peer_obj.get("CurAddr") or "").strip() or None
                online = bool(peer_obj.get("Online", False))
                is_android = (peer_os or "").lower() == "android"
                rec_target = cls._recommend_peer_adb_target(ts_ips, cur_addr, config)
                peers.append(
                    TailscalePeerInfo(
                        hostname=hostname,
                        dns_name=dns_raw or None,
                        os=peer_os,
                        tailscale_ips=ts_ips,
                        cur_addr=cur_addr,
                        online=online,
                        is_android=is_android,
                        recommended_adb_target=rec_target,
                    )
                )

        peers.sort(key=lambda p: (not p.is_android, not p.online, p.hostname.lower()))

        ready = backend_state == "Running" and len(self_ips) > 0
        degraded = config.enabled and not ready

        if ready:
            ip_summary = ", ".join(self_ips[:2])
            android_online = sum(1 for p in peers if p.is_android and p.online)
            guidance = (
                f"Tailscale 组网已就绪（本机 {ip_summary}），"
                f"发现 {len(peers)} 个节点（在线 Android 节点 {android_online} 台）。"
            )
        elif backend_state == "NeedsLogin":
            guidance = (
                "Tailscale 尚未登录账号，已软降级为 USB 与局域网无线 ADB 模式（不影响本地设备）。"
                "完成 Tailscale 登录后即可跨网直连。"
            )
        elif backend_state in ("NoState", "Starting"):
            guidance = (
                "Tailscale 服务正在启动或尚未初始化，"
                "已软降级为 USB 与局域网无线 ADB 模式，不阻塞当前使用。"
            )
        elif backend_state == "Stopped":
            guidance = (
                "Tailscale 已处于停止状态（tailscale down），已软降级为 USB 与局域网无线 ADB 模式。"
            )
        else:
            guidance = (
                f"Tailscale 当前状态为 {backend_state}，已自动软降级为 USB 与局域网无线 ADB 模式。"
            )

        return TailscaleStatus(
            enabled=config.enabled,
            cli_installed=cli_installed,
            backend_state=backend_state,
            ready=ready,
            degraded=degraded,
            self_hostname=self_hostname,
            self_ips=self_ips,
            auth_url=auth_url,
            health_warnings=health_warnings,
            peers=peers,
            guidance=guidance,
        )

    def get_status(self) -> TailscaleStatus:
        """Probe local Tailscale status without ever blocking or raising on unready hosts."""
        config = self.get_config()
        cli = self.resolve_cli_path(config)

        if not config.enabled:
            return TailscaleStatus(
                enabled=False,
                cli_installed=cli is not None,
                backend_state="Disabled",
                ready=False,
                degraded=False,
                guidance="Tailscale 虚拟组网已在配置中关闭，当前仅使用 USB 与局域网无线 ADB。",
            )

        if cli is None:
            return TailscaleStatus(
                enabled=True,
                cli_installed=False,
                backend_state="NotInstalled",
                ready=False,
                degraded=True,
                guidance=(
                    "未检测到本机 Tailscale 客户端，已自动软降级为 USB 与局域网无线 ADB 模式"
                    "（不阻塞本地使用）。安装并登录 Tailscale 后即可启用异地组网直连。"
                ),
            )

        try:
            proc = subprocess.run(
                [cli, "status", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return TailscaleStatus(
                enabled=True,
                cli_installed=True,
                backend_state="Timeout",
                ready=False,
                degraded=True,
                health_warnings=["tailscale status --json 探测超时"],
                guidance="Tailscale 状态探测超时，已自动软降级为 USB 与局域网无线 ADB 模式。",
            )
        except OSError as exc:
            return TailscaleStatus(
                enabled=True,
                cli_installed=False,
                backend_state="Error",
                ready=False,
                degraded=True,
                health_warnings=[str(exc)],
                guidance="无法调用 Tailscale 客户端，已自动软降级为 USB 与局域网无线 ADB 模式。",
            )

        stdout = (proc.stdout or "").strip()
        if stdout.startswith("{"):
            try:
                parsed = json.loads(stdout)
                if isinstance(parsed, dict):
                    return self.parse_status_json(parsed, config, cli_installed=True)
            except json.JSONDecodeError:
                pass

        err_detail = (proc.stderr or stdout or "Tailscale daemon unreachable").strip()
        return TailscaleStatus(
            enabled=True,
            cli_installed=True,
            backend_state="Stopped",
            ready=False,
            degraded=True,
            health_warnings=[err_detail] if err_detail else [],
            guidance="Tailscale 后台服务未启动或未连接，已软降级为 USB 与局域网无线 ADB 模式。",
        )
