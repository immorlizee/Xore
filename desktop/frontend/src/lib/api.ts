import type {
  ActionEvent,
  ActionMemoryEntry,
  DeviceInfo,
  EngineStatusInfo,
  HealthResponse,
  TaskRequest,
  TaskResponse,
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
