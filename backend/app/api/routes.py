"""FastAPI HTTP routes for health, Tailscale networking, wireless/USB ADB, AI tasks, and Memory."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query

from app.api import ws as ws_module
from app.devices.adb import ADBManager, normalize_wireless_endpoint
from app.devices.transport import TransportManager, is_standalone_ddremote_serial
from app.engines.mobilerun import _detect_llm_env
from app.engines.uitars import detect_uitars_env
from app.schemas.action import (
    ActionEvent,
    EngineStatusInfo,
    TaskHintRequest,
    TaskRequest,
    TaskResponse,
    TaskStatus,
)
from app.schemas.device import (
    DeviceConnectionType,
    DeviceInfo,
    DeviceState,
    HealthResponse,
    PortalStatus,
)
from app.schemas.memory import ActionMemoryEntry, MemoryClearResponse, MemoryDeleteResponse
from app.schemas.network import (
    DiscoveredWirelessEndpoint,
    TailscaleConfig,
    TailscaleStatus,
    WirelessActionResponse,
    WirelessConnectRequest,
    WirelessDisconnectRequest,
    WirelessDiscoverySource,
    WirelessPairRequest,
    WirelessTcpipRequest,
)
from app.schemas.transport import (
    DDRemotePairRequest,
    DDRemoteUnlockRequest,
    DeviceTransportStatus,
    TransportActionResponse,
    TransportConfigureRequest,
    VirtualDisplayLaunchRequest,
)
from app.services.memory_store import ActionMemoryStore
from app.services.tailscale_manager import (
    TailscaleManager,
    extract_host_from_endpoint,
    is_tailscale_ip,
)
from app.services.task_manager import TaskManager

router = APIRouter(prefix="/api/v1", tags=["v1"])
adb_manager = ADBManager()
transport_manager = TransportManager(adb=adb_manager)
ws_module.transport_manager = transport_manager
tailscale_manager = TailscaleManager()
memory_store = ActionMemoryStore()
task_manager = TaskManager(
    memory_store=memory_store,
    adb=adb_manager,
    transport=transport_manager,
)


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    available = adb_manager.is_available()
    devices = adb_manager.list_devices(include_details=False) if available else []
    return HealthResponse(
        status="ok",
        adb_available=available,
        connected_devices=len(devices),
        timestamp=datetime.now(UTC),
    )


@router.get("/engines", response_model=list[EngineStatusInfo])
def list_engines() -> list[EngineStatusInfo]:
    llm_cfg = _detect_llm_env()
    mr_ready = bool(llm_cfg["provider"])
    mr_label = llm_cfg.get("display_name") or llm_cfg["provider"]
    ut_cfg = detect_uitars_env()
    ut_ready = bool(ut_cfg["api_base"])
    ut_label = ut_cfg.get("display_name") or "OpenAI-Vision"

    return [
        EngineStatusInfo(
            engine="auto",
            available=mr_ready or ut_ready,
            provider=mr_label or (ut_label if ut_ready else None),
            model=llm_cfg["model"] or ut_cfg["model"],
            detail="主引擎 Mobilerun 优先，失败时自动串行切换至 UI-TARS 纯视觉兜底（禁止并行投票）",
        ),
        EngineStatusInfo(
            engine="mobilerun",
            available=mr_ready,
            provider=mr_label,
            model=llm_cfg["model"],
            detail=(
                f"已配置 {mr_label} / {llm_cfg['model']}"
                if mr_ready
                else "点击右上角「配置 AI」设置主推理模型与 API Key"
            ),
        ),
        EngineStatusInfo(
            engine="ui_tars",
            available=ut_ready,
            provider=ut_label if ut_ready else None,
            model=ut_cfg["model"],
            detail=(
                f"已配置 {ut_label} / {ut_cfg['model']}"
                if ut_ready
                else "点击右上角「配置 AI」设置视觉兜底端点与 API Key"
            ),
        ),
    ]


@router.get("/network/tailscale", response_model=TailscaleStatus)
def get_tailscale_status() -> TailscaleStatus:
    return tailscale_manager.get_status()


@router.get("/network/tailscale/config", response_model=TailscaleConfig)
def get_tailscale_config() -> TailscaleConfig:
    return tailscale_manager.get_config()


@router.put("/network/tailscale/config", response_model=TailscaleConfig)
def update_tailscale_config(payload: TailscaleConfig) -> TailscaleConfig:
    return tailscale_manager.update_config(payload)


@router.get("/devices", response_model=list[DeviceInfo])
def list_devices(
    details: bool = Query(
        default=False,
        description=(
            "Fetch resolution, Android version, WLAN IP, Portal status, "
            "and active TransportAdapter"
        ),
    ),
) -> list[DeviceInfo]:
    devices = adb_manager.list_devices(include_details=details)
    existing_hosts: set[str] = set()
    for dev in devices:
        host = extract_host_from_endpoint(dev.serial)
        if host:
            existing_hosts.add(host)
        if dev.remote_addr:
            rem_host = extract_host_from_endpoint(dev.remote_addr) or dev.remote_addr
            if rem_host:
                existing_hosts.add(rem_host)

    standalone = transport_manager.list_standalone_devices(existing_hosts=existing_hosts)
    devices.extend(standalone)

    if details:
        for dev in devices:
            dev.transport = transport_manager.get_status(
                dev.serial,
                device=dev,
                probe_network=False,
            )
    return devices


@router.get("/devices/wireless/discover", response_model=list[DiscoveredWirelessEndpoint])
def discover_wireless_devices() -> list[DiscoveredWirelessEndpoint]:
    ts_config = tailscale_manager.get_config()
    current_devices = adb_manager.list_devices(include_details=False)
    connected_serials = {d.serial for d in current_devices}

    endpoints: list[DiscoveredWirelessEndpoint] = []
    seen_addrs: set[tuple[str, str]] = set()

    # 1. Local LAN mDNS services (_adb-tls-connect / _adb-tls-pairing / _adb._tcp)
    for item in adb_manager.list_mdns_services(connected_serials=connected_serials):
        key = (item.address, item.source.value)
        if key not in seen_addrs:
            seen_addrs.add(key)
            endpoints.append(item)

    # 2. Attached USB devices with an active Wi-Fi IPv4 (1-click USB -> Wireless switch)
    for dev in current_devices:
        if dev.connection_type == DeviceConnectionType.USB and dev.state == DeviceState.ONLINE:
            wlan_ip = adb_manager.get_device_wlan_ip(dev.serial)
            if not wlan_ip:
                continue
            addr = f"{wlan_ip}:{ts_config.default_adb_port}"
            key = (addr, WirelessDiscoverySource.USB_WLAN.value)
            if key in seen_addrs:
                continue
            seen_addrs.add(key)
            endpoints.append(
                DiscoveredWirelessEndpoint(
                    name=dev.model or dev.serial,
                    address=addr,
                    host=wlan_ip,
                    port=ts_config.default_adb_port,
                    source=WirelessDiscoverySource.USB_WLAN,
                    requires_pairing=False,
                    already_connected=addr in connected_serials,
                    usb_serial=dev.serial,
                    detail=f"USB 设备 {dev.serial} 的 Wi-Fi 地址，可一键开启 TCP/IP 转为无线连接",
                )
            )

    # 3. Tailscale virtual network peers (when enabled & ready)
    if ts_config.enabled:
        ts_status = tailscale_manager.get_status()
        if ts_status.ready:
            for peer in ts_status.peers:
                if not (peer.online or peer.is_android):
                    continue
                if not peer.recommended_adb_target:
                    continue
                try:
                    norm_addr, host, port = normalize_wireless_endpoint(
                        peer.recommended_adb_target,
                        default_port=ts_config.default_adb_port,
                    )
                except ValueError:
                    continue
                key = (norm_addr, WirelessDiscoverySource.TAILSCALE_PEER.value)
                if key in seen_addrs:
                    continue
                seen_addrs.add(key)
                route_note = (
                    "Tailscale 异地虚拟组网直连"
                    if is_tailscale_ip(host)
                    else "Tailscale 节点（同局域网优先直连）"
                )
                os_label = f" · {peer.os}" if peer.os else ""
                endpoints.append(
                    DiscoveredWirelessEndpoint(
                        name=peer.hostname,
                        address=norm_addr,
                        host=host,
                        port=port,
                        source=WirelessDiscoverySource.TAILSCALE_PEER,
                        requires_pairing=False,
                        already_connected=norm_addr in connected_serials,
                        detail=f"{route_note}{os_label}",
                    )
                )

    return endpoints


@router.post("/devices/wireless/pair", response_model=WirelessActionResponse)
def pair_wireless_device(payload: WirelessPairRequest) -> WirelessActionResponse:
    try:
        return adb_manager.pair_wireless(payload.address, payload.pairing_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/devices/wireless/connect", response_model=WirelessActionResponse)
def connect_wireless_device(payload: WirelessConnectRequest) -> WirelessActionResponse:
    ts_config = tailscale_manager.get_config()
    try:
        norm_addr, host, _ = normalize_wireless_endpoint(
            payload.address,
            default_port=ts_config.default_adb_port,
            require_port=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if is_tailscale_ip(host) and (not ts_config.enabled or not ts_config.adb_over_tailscale):
        raise HTTPException(
            status_code=400,
            detail="当前组网配置已禁用通过 Tailscale 虚拟 IP 连接无线 ADB，请先在组网配置中开启。",
        )

    return adb_manager.connect_wireless(norm_addr, default_port=ts_config.default_adb_port)


@router.post("/devices/wireless/disconnect", response_model=WirelessActionResponse)
def disconnect_wireless_device(payload: WirelessDisconnectRequest) -> WirelessActionResponse:
    if payload.address and is_standalone_ddremote_serial(payload.address.strip()):
        target = payload.address.strip()
        removed = transport_manager.remove_standalone_device(target)
        return WirelessActionResponse(
            success=removed,
            address=target,
            message=(
                f"已移除独立 DD-Remote 设备 {target}"
                if removed
                else f"未找到独立 DD-Remote 设备 {target}"
            ),
        )
    ts_config = tailscale_manager.get_config()
    try:
        return adb_manager.disconnect_wireless(
            payload.address,
            default_port=ts_config.default_adb_port,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/devices/{serial}/tcpip", response_model=WirelessActionResponse)
def enable_device_tcpip(
    serial: str,
    payload: WirelessTcpipRequest | None = None,
) -> WirelessActionResponse:
    device = adb_manager.get_device(serial, include_details=False)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    req = payload or WirelessTcpipRequest()
    try:
        return adb_manager.enable_tcpip(serial, port=req.port, auto_connect=req.auto_connect)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/devices/{serial}", response_model=DeviceInfo)
def get_device(serial: str) -> DeviceInfo:
    device = adb_manager.get_device(serial, include_details=True)
    if device is None:
        device = transport_manager.get_standalone_device(serial)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    device.transport = transport_manager.get_status(
        device.serial,
        device=device,
        probe_network=False,
    )
    return device


@router.get("/devices/{serial}/transport", response_model=DeviceTransportStatus)
def get_device_transport(
    serial: str,
    probe: bool = Query(
        default=False,
        description="Actively probe DD-Remote TLS SPKI & virtual display status",
    ),
) -> DeviceTransportStatus:
    device = adb_manager.get_device(serial, include_details=True)
    if device is None:
        device = transport_manager.get_standalone_device(serial)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    return transport_manager.get_status(serial, device=device, probe_network=probe)


@router.put("/devices/{serial}/transport/config", response_model=TransportActionResponse)
def update_device_transport_config(
    serial: str,
    payload: TransportConfigureRequest,
) -> TransportActionResponse:
    try:
        return transport_manager.configure_device(serial, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/devices/{serial}/transport/ddremote/pair", response_model=TransportActionResponse)
def pair_device_dd_remote(
    serial: str,
    payload: DDRemotePairRequest,
) -> TransportActionResponse:
    try:
        return transport_manager.pair_dd_remote(serial, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/devices/{serial}/transport/ddremote/unlock", response_model=TransportActionResponse)
def unlock_device_dd_remote(
    serial: str,
    payload: DDRemoteUnlockRequest,
) -> TransportActionResponse:
    try:
        return transport_manager.unlock_dd_remote(serial, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/devices/{serial}/transport/launch", response_model=TransportActionResponse)
def launch_app_on_device_transport(
    serial: str,
    payload: VirtualDisplayLaunchRequest,
) -> TransportActionResponse:
    device = adb_manager.get_device(serial, include_details=False)
    if device is None:
        device = transport_manager.get_standalone_device(serial)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    try:
        return transport_manager.launch_on_active_display(serial, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/devices/{serial}/portal", response_model=PortalStatus)
def get_device_portal(serial: str) -> PortalStatus:
    device = adb_manager.get_device(serial, include_details=False)
    if device is None:
        raise HTTPException(status_code=404, detail=f"Device '{serial}' not found.")
    return adb_manager.check_portal_status(serial)


@router.post("/tasks", response_model=TaskResponse, status_code=201)
async def create_task(request: TaskRequest) -> TaskResponse:
    try:
        return await task_manager.start_task(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/tasks", response_model=list[TaskResponse])
def list_tasks(
    device_serial: str | None = Query(default=None, description="Filter by device serial"),
) -> list[TaskResponse]:
    return task_manager.list_tasks(device_serial=device_serial)


@router.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str) -> TaskResponse:
    managed = task_manager.get_task(task_id)
    if managed is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return managed.to_response()


@router.get("/tasks/{task_id}/events", response_model=list[ActionEvent])
def get_task_events(task_id: str) -> list[ActionEvent]:
    managed = task_manager.get_task(task_id)
    if managed is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return managed.events


@router.post("/tasks/{task_id}/hint", response_model=ActionEvent)
async def send_task_hint(task_id: str, payload: TaskHintRequest) -> ActionEvent:
    event = await task_manager.send_hint(task_id, payload.hint)
    if event is None:
        raise HTTPException(
            status_code=404,
            detail=f"Running task '{task_id}' not found.",
        )
    return event


@router.post("/tasks/{task_id}/stop", response_model=TaskResponse)
async def stop_task(task_id: str) -> TaskResponse:
    stopped = await task_manager.stop_task(task_id)
    if stopped is None:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return stopped


@router.post("/devices/{serial}/stop", response_model=list[TaskResponse])
async def stop_device_tasks(serial: str) -> list[TaskResponse]:
    stopped: list[TaskResponse] = []
    for task in task_manager.list_tasks(device_serial=serial):
        if task.status == TaskStatus.RUNNING:
            res = await task_manager.stop_task(task.task_id)
            if res is not None:
                stopped.append(res)
    return stopped


@router.get("/memories", response_model=list[ActionMemoryEntry])
def list_memories(
    q: str | None = Query(default=None, description="Keyword search across instructions & steps"),
    app_package: str | None = Query(default=None, description="Filter by Android package name"),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ActionMemoryEntry]:
    return memory_store.list_memories(query=q, app_package=app_package, limit=limit)


@router.delete("/memories/{memory_id}", response_model=MemoryDeleteResponse)
def delete_memory(memory_id: str) -> MemoryDeleteResponse:
    ok = memory_store.delete_memory(memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")
    return MemoryDeleteResponse(deleted=True, memory_id=memory_id)


@router.delete("/memories", response_model=MemoryClearResponse)
def clear_memories(
    app_package: str | None = Query(default=None, description="Optional package filter"),
) -> MemoryClearResponse:
    count = memory_store.clear_memories(app_package=app_package)
    return MemoryClearResponse(deleted_count=count)


@router.get("/devices/{serial}/ocr")
def run_device_ocr(serial: str) -> dict[str, object]:
    """Run singleton GPU/CPU RapidOCR on the device using video-stream frame first."""
    import time

    from app.api.ws import get_latest_stream_frame_jpeg
    from app.services.ocr_service import OCRService

    t0 = time.perf_counter()
    source = "video_stream"
    frame = get_latest_stream_frame_jpeg(serial)
    if not frame:
        source = "transport_capture"
        frame, _ = transport_manager.capture_frame(serial)
    capture_ms = round((time.perf_counter() - t0) * 1000, 1)

    if not frame:
        raise HTTPException(status_code=503, detail=f"Unable to capture frame for '{serial}'.")

    svc = OCRService.instance()
    items, ocr_sec = svc.recognize_bytes(frame)
    return {
        "serial": serial,
        "frame_source": source,
        "using_cuda": svc.using_cuda,
        "active_provider": svc.active_provider,
        "fallback_reason": svc.fallback_reason,
        "providers": svc.providers,
        "capture_ms": capture_ms,
        "ocr_ms": round(ocr_sec * 1000, 1),
        "count": len(items),
        "items": [
            {
                "text": it.text,
                "confidence": round(it.confidence, 3),
                "center_x": it.center_x,
                "center_y": it.center_y,
            }
            for it in items
        ],
    }
