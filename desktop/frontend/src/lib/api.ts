import type {
  ActionEvent,
  ActionMemoryEntry,
  DDRemotePairRequest,
  DDRemoteUnlockRequest,
  DeviceInfo,
  DeviceTransportStatus,
  DiscoveredWirelessEndpoint,
  EngineStatusInfo,
  HealthResponse,
  TailscaleConfig,
  TailscaleStatus,
  TaskRequest,
  TaskResponse,
  TransportActionResponse,
  TransportConfigureRequest,
  VirtualDisplayLaunchRequest,
  WirelessActionResponse,
  WirelessPairRequest,
  WirelessTcpipRequest,
} from "../types/api";

const DEFAULT_BACKEND_URL = "http://127.0.0.1:8765";

export async function resolveBackendUrl(): Promise<string> {
  if (window.xore?.getBackendUrl) {
    try {
      return await window.xore.getBackendUrl();
    } catch {
      return DEFAULT_BACKEND_URL;
    }
  }
  if (
    import.meta.env.PROD &&
    typeof window !== "undefined" &&
    window.location.protocol.startsWith("http")
  ) {
    return window.location.origin;
  }
  return DEFAULT_BACKEND_URL;
}

export function toWsUrl(httpBaseUrl: string, path: string): string {
  const wsBase = httpBaseUrl.replace(/^http/, "ws").replace(/\/$/, "");
  return `${wsBase}${path}`;
}

export async function fetchHealth(baseUrl: string): Promise<HealthResponse> {
  const res = await fetch(`${baseUrl}/api/v1/health`);
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return (await res.json()) as HealthResponse;
}

export async function fetchEngines(baseUrl: string): Promise<EngineStatusInfo[]> {
  const res = await fetch(`${baseUrl}/api/v1/engines`);
  if (!res.ok) throw new Error(`Failed to fetch engines: ${res.status}`);
  return (await res.json()) as EngineStatusInfo[];
}

export async function fetchDevices(
  baseUrl: string,
  details = true,
): Promise<DeviceInfo[]> {
  const res = await fetch(`${baseUrl}/api/v1/devices?details=${details}`);
  if (!res.ok) throw new Error(`Failed to fetch devices: ${res.status}`);
  return (await res.json()) as DeviceInfo[];
}

export async function triggerDemoAction(
  baseUrl: string,
  serial: string,
): Promise<ActionEvent> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/actions/demo`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(`Failed to trigger demo action: ${res.status}`);
  return (await res.json()) as ActionEvent;
}

export async function createTask(
  baseUrl: string,
  payload: TaskRequest,
): Promise<TaskResponse> {
  const res = await fetch(`${baseUrl}/api/v1/tasks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      engine: "auto",
      max_steps: 30,
      use_memory: true,
      ...payload,
    }),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `Failed to start task: ${res.status}`);
  }
  return (await res.json()) as TaskResponse;
}

export async function fetchTasks(
  baseUrl: string,
  deviceSerial?: string,
): Promise<TaskResponse[]> {
  const qs = deviceSerial ? `?device_serial=${encodeURIComponent(deviceSerial)}` : "";
  const res = await fetch(`${baseUrl}/api/v1/tasks${qs}`);
  if (!res.ok) throw new Error(`Failed to fetch tasks: ${res.status}`);
  return (await res.json()) as TaskResponse[];
}

export async function fetchTaskEvents(
  baseUrl: string,
  taskId: string,
): Promise<ActionEvent[]> {
  const res = await fetch(`${baseUrl}/api/v1/tasks/${encodeURIComponent(taskId)}/events`);
  if (!res.ok) throw new Error(`Failed to fetch task events: ${res.status}`);
  return (await res.json()) as ActionEvent[];
}

export async function stopTask(
  baseUrl: string,
  taskId: string,
): Promise<TaskResponse> {
  const res = await fetch(`${baseUrl}/api/v1/tasks/${encodeURIComponent(taskId)}/stop`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(`Failed to stop task: ${res.status}`);
  return (await res.json()) as TaskResponse;
}

export async function sendTaskHint(
  baseUrl: string,
  taskId: string,
  hint: string,
): Promise<ActionEvent> {
  const res = await fetch(`${baseUrl}/api/v1/tasks/${encodeURIComponent(taskId)}/hint`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ hint }),
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(errText || `Failed to send hint: ${res.status}`);
  }
  return (await res.json()) as ActionEvent;
}

export async function stopDeviceTasks(
  baseUrl: string,
  serial: string,
): Promise<TaskResponse[]> {
  const res = await fetch(`${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/stop`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(`Failed to stop device tasks: ${res.status}`);
  return (await res.json()) as TaskResponse[];
}

export async function fetchMemories(
  baseUrl: string,
  query?: string,
  appPackage?: string,
): Promise<ActionMemoryEntry[]> {
  const params = new URLSearchParams();
  if (query && query.trim()) params.set("q", query.trim());
  if (appPackage && appPackage.trim()) params.set("app_package", appPackage.trim());
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${baseUrl}/api/v1/memories${qs}`);
  if (!res.ok) throw new Error(`Failed to fetch memories: ${res.status}`);
  return (await res.json()) as ActionMemoryEntry[];
}

export async function deleteMemory(baseUrl: string, memoryId: string): Promise<void> {
  const res = await fetch(`${baseUrl}/api/v1/memories/${encodeURIComponent(memoryId)}`, {
    method: "DELETE",
  });
  if (!res.ok) throw new Error(`Failed to delete memory: ${res.status}`);
}

export async function clearMemories(baseUrl: string): Promise<number> {
  const res = await fetch(`${baseUrl}/api/v1/memories`, { method: "DELETE" });
  if (!res.ok) throw new Error(`Failed to clear memories: ${res.status}`);
  const data = (await res.json()) as { deleted_count: number };
  return data.deleted_count;
}

async function parseApiError(res: Response, fallback: string): Promise<string> {
  try {
    const text = await res.text();
    if (!text) return `${fallback} (${res.status})`;
    const parsed = JSON.parse(text) as { detail?: unknown };
    if (typeof parsed.detail === "string") return parsed.detail;
    return text;
  } catch {
    return `${fallback} (${res.status})`;
  }
}

export async function fetchTailscaleStatus(baseUrl: string): Promise<TailscaleStatus> {
  const res = await fetch(`${baseUrl}/api/v1/network/tailscale`);
  if (!res.ok) throw new Error(await parseApiError(res, "获取 Tailscale 状态失败"));
  return (await res.json()) as TailscaleStatus;
}

export async function fetchTailscaleConfig(baseUrl: string): Promise<TailscaleConfig> {
  const res = await fetch(`${baseUrl}/api/v1/network/tailscale/config`);
  if (!res.ok) throw new Error(await parseApiError(res, "获取 Tailscale 配置失败"));
  return (await res.json()) as TailscaleConfig;
}

export async function updateTailscaleConfig(
  baseUrl: string,
  config: TailscaleConfig,
): Promise<TailscaleConfig> {
  const res = await fetch(`${baseUrl}/api/v1/network/tailscale/config`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(config),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "保存 Tailscale 配置失败"));
  return (await res.json()) as TailscaleConfig;
}

export async function discoverWirelessDevices(
  baseUrl: string,
): Promise<DiscoveredWirelessEndpoint[]> {
  const res = await fetch(`${baseUrl}/api/v1/devices/wireless/discover`);
  if (!res.ok) throw new Error(await parseApiError(res, "扫描无线设备失败"));
  return (await res.json()) as DiscoveredWirelessEndpoint[];
}

export async function pairWirelessDevice(
  baseUrl: string,
  payload: WirelessPairRequest,
): Promise<WirelessActionResponse> {
  const res = await fetch(`${baseUrl}/api/v1/devices/wireless/pair`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "无线配对失败"));
  return (await res.json()) as WirelessActionResponse;
}

export async function connectWirelessDevice(
  baseUrl: string,
  address: string,
): Promise<WirelessActionResponse> {
  const res = await fetch(`${baseUrl}/api/v1/devices/wireless/connect`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address }),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "无线连接失败"));
  return (await res.json()) as WirelessActionResponse;
}

export async function disconnectWirelessDevice(
  baseUrl: string,
  address?: string | null,
): Promise<WirelessActionResponse> {
  const res = await fetch(`${baseUrl}/api/v1/devices/wireless/disconnect`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address: address ?? null }),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "断开无线设备失败"));
  return (await res.json()) as WirelessActionResponse;
}

export async function enableDeviceTcpip(
  baseUrl: string,
  serial: string,
  payload: WirelessTcpipRequest = { port: 5555, auto_connect: true },
): Promise<WirelessActionResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/tcpip`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "开启无线 TCP/IP 失败"));
  return (await res.json()) as WirelessActionResponse;
}

export async function fetchDeviceTransport(
  baseUrl: string,
  serial: string,
  probe = false,
): Promise<DeviceTransportStatus> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/transport?probe=${probe}`,
  );
  if (!res.ok) throw new Error(await parseApiError(res, "获取设备传输通道状态失败"));
  return (await res.json()) as DeviceTransportStatus;
}

export async function updateDeviceTransportConfig(
  baseUrl: string,
  serial: string,
  payload: TransportConfigureRequest,
): Promise<TransportActionResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/transport/config`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "更新传输通道配置失败"));
  return (await res.json()) as TransportActionResponse;
}

export async function pairDeviceDDRemote(
  baseUrl: string,
  serial: string,
  payload: DDRemotePairRequest,
): Promise<TransportActionResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/transport/ddremote/pair`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "DD-Remote 虚拟屏配对失败"));
  return (await res.json()) as TransportActionResponse;
}

export async function unlockDeviceDDRemote(
  baseUrl: string,
  serial: string,
  payload: DDRemoteUnlockRequest,
): Promise<TransportActionResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/transport/ddremote/unlock`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "DD-Remote 虚拟屏解锁失败"));
  return (await res.json()) as TransportActionResponse;
}

export async function launchOnDeviceTransport(
  baseUrl: string,
  serial: string,
  payload: VirtualDisplayLaunchRequest,
): Promise<TransportActionResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/devices/${encodeURIComponent(serial)}/transport/launch`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "启动应用至目标屏幕失败"));
  return (await res.json()) as TransportActionResponse;
}
