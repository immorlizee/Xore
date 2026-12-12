import type {
  AccountBindingUpdateRequest,
  AccountConstitution,
  ActionEvent,
  ActionMemoryEntry,
  ApprovalMode,
  AuditLogCreateRequest,
  AuditLogEntry,
  CandidateSignal,
  CircuitBreakerResetRequest,
  CircuitBreakerStatus,
  CircuitBreakerTripRequest,
  ComplianceValidateResponse,
  DDRemotePairRequest,
  DDRemoteUnlockRequest,
  DeviceInfo,
  DeviceTransportStatus,
  DiscoveredWirelessEndpoint,
  EngineStatusInfo,
  ExtensionsStatusResponse,
  HealthResponse,
  LeadClue,
  MorningGateBatch,
  MorningGateDecisionRequest,
  NotifierChannelUpdate,
  NotifiersConfigResponse,
  NotifierSendResult,
  NotifierTestRequest,
  OCRRuntimeStatus,
  OwnMetrics7dSnapshot,
  OwnMetricsEvaluateRequest,
  PerceptionCollectRequest,
  PerceptionCollectResponse,
  RssSourceItem,
  SchedulerStatus,
  ScreenPostDigest,
  SlotCheckRequest,
  SlotCheckResponse,
  SocialAccount,
  SocialAccountCreateRequest,
  SocialAccountUpdateRequest,
  SocialPlatform,
  TailscaleConfig,
  TailscaleStatus,
  TaskCategory,
  TaskRequest,
  TaskResponse,
  TimeSlotRule,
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

// --- Phase C: Five-Layer Supervisory Social Ops Governance API ---

export async function fetchSocialAccounts(baseUrl: string): Promise<SocialAccount[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts`);
  if (!res.ok) throw new Error(await parseApiError(res, "获取社媒账号列表失败"));
  return (await res.json()) as SocialAccount[];
}

export async function createSocialAccount(
  baseUrl: string,
  payload: SocialAccountCreateRequest,
): Promise<SocialAccount> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "创建社媒账号失败"));
  return (await res.json()) as SocialAccount;
}

export async function updateSocialAccount(
  baseUrl: string,
  accountId: string,
  payload: SocialAccountUpdateRequest,
): Promise<SocialAccount> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "更新社媒账号失败"));
  return (await res.json()) as SocialAccount;
}

export async function deleteSocialAccount(
  baseUrl: string,
  accountId: string,
): Promise<void> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "删除社媒账号失败"));
}

export async function updateAccountBinding(
  baseUrl: string,
  accountId: string,
  payload: AccountBindingUpdateRequest,
): Promise<SocialAccount> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/binding`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "更新账号设备绑定失败"));
  return (await res.json()) as SocialAccount;
}

export async function updateAccountApprovalModes(
  baseUrl: string,
  accountId: string,
  approvalModes: Partial<Record<TaskCategory, ApprovalMode>>,
): Promise<SocialAccount> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/approval-modes`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approval_modes: approvalModes }),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "切换审批/自动模式失败"));
  return (await res.json()) as SocialAccount;
}

export async function fetchAccountConstitution(
  baseUrl: string,
  accountId: string,
): Promise<AccountConstitution> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/constitution`,
  );
  if (!res.ok) throw new Error(await parseApiError(res, "读取账号宪法失败"));
  return (await res.json()) as AccountConstitution;
}

export async function updateAccountConstitution(
  baseUrl: string,
  accountId: string,
  payload: AccountConstitution,
): Promise<AccountConstitution> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/constitution`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "保存账号宪法失败"));
  return (await res.json()) as AccountConstitution;
}

export async function importCharacterCardV2(
  baseUrl: string,
  accountId: string,
  card: Record<string, unknown>,
): Promise<AccountConstitution> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/character/import-v2`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ card }),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "导入 Character Card V2 失败"));
  return (await res.json()) as AccountConstitution;
}

export async function validateConstitutionText(
  baseUrl: string,
  accountId: string,
  text: string,
  scene: "post" | "chat" = "post",
): Promise<ComplianceValidateResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/constitution/validate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, scene }),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "执行宪法合规校验失败"));
  return (await res.json()) as ComplianceValidateResponse;
}

export async function fetchSchedulerStatus(baseUrl: string): Promise<SchedulerStatus> {
  const res = await fetch(`${baseUrl}/api/v1/social/scheduler/status`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取排班器状态失败"));
  return (await res.json()) as SchedulerStatus;
}

export async function pauseScheduler(baseUrl: string): Promise<SchedulerStatus> {
  const res = await fetch(`${baseUrl}/api/v1/social/scheduler/pause`, { method: "POST" });
  if (!res.ok) throw new Error(await parseApiError(res, "暂停排班失败"));
  return (await res.json()) as SchedulerStatus;
}

export async function resumeScheduler(baseUrl: string): Promise<SchedulerStatus> {
  const res = await fetch(`${baseUrl}/api/v1/social/scheduler/resume`, { method: "POST" });
  if (!res.ok) throw new Error(await parseApiError(res, "恢复排班失败"));
  return (await res.json()) as SchedulerStatus;
}

export async function updateSchedulerSlots(
  baseUrl: string,
  slots: TimeSlotRule[],
): Promise<SchedulerStatus> {
  const res = await fetch(`${baseUrl}/api/v1/social/scheduler/slots`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ slots }),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "更新错峰排班时间片失败"));
  return (await res.json()) as SchedulerStatus;
}

export async function checkSchedulerSlot(
  baseUrl: string,
  payload: SlotCheckRequest,
): Promise<SlotCheckResponse> {
  const res = await fetch(`${baseUrl}/api/v1/social/scheduler/check-slot`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "排班时间片试检失败"));
  return (await res.json()) as SlotCheckResponse;
}

export async function fetchAuditLogs(
  baseUrl: string,
  filters: {
    account_id?: string;
    device_serial?: string;
    platform?: SocialPlatform;
    task_category?: TaskCategory;
    status?: string;
    limit?: number;
  } = {},
): Promise<AuditLogEntry[]> {
  const params = new URLSearchParams();
  if (filters.account_id) params.set("account_id", filters.account_id);
  if (filters.device_serial) params.set("device_serial", filters.device_serial);
  if (filters.platform) params.set("platform", filters.platform);
  if (filters.task_category) params.set("task_category", filters.task_category);
  if (filters.status) params.set("status", filters.status);
  if (filters.limit) params.set("limit", String(filters.limit));
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${baseUrl}/api/v1/social/audit-logs${qs}`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取归属审计账本失败"));
  return (await res.json()) as AuditLogEntry[];
}

export async function createAuditLog(
  baseUrl: string,
  payload: AuditLogCreateRequest,
): Promise<AuditLogEntry> {
  const res = await fetch(`${baseUrl}/api/v1/social/audit-logs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "写入归属审计记录失败"));
  return (await res.json()) as AuditLogEntry;
}

export async function fetchCircuitBreakers(baseUrl: string): Promise<CircuitBreakerStatus[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/circuit-breakers`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取熔断器状态失败"));
  return (await res.json()) as CircuitBreakerStatus[];
}

export async function tripCircuitBreaker(
  baseUrl: string,
  accountId: string,
  payload: CircuitBreakerTripRequest,
): Promise<CircuitBreakerStatus> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/circuit-breakers/${encodeURIComponent(accountId)}/trip`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "触发熔断失败"));
  return (await res.json()) as CircuitBreakerStatus;
}

export async function resetCircuitBreaker(
  baseUrl: string,
  accountId: string,
  payload: CircuitBreakerResetRequest,
): Promise<CircuitBreakerStatus> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/circuit-breakers/${encodeURIComponent(accountId)}/reset`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "人工复位熔断器失败"));
  return (await res.json()) as CircuitBreakerStatus;
}

export async function fetchSocialExtensionsStatus(
  baseUrl: string,
): Promise<ExtensionsStatusResponse> {
  const res = await fetch(`${baseUrl}/api/v1/social/extensions/status`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取扩展桥接槽状态失败"));
  return (await res.json()) as ExtensionsStatusResponse;
}

// --- Phase D (M2): Perception, RapidOCR, RSS & Morning Gate APIs ---

export async function fetchOcrRuntimeStatus(baseUrl: string): Promise<OCRRuntimeStatus> {
  const res = await fetch(`${baseUrl}/api/v1/social/ocr/status`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取 OCR 运行时状态失败"));
  return (await res.json()) as OCRRuntimeStatus;
}

export async function benchmarkDeviceOcr(
  baseUrl: string,
  serial: string,
): Promise<ScreenPostDigest> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/ocr/benchmark/${encodeURIComponent(serial)}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "真机 OCR 测速失败"));
  return (await res.json()) as ScreenPostDigest;
}

export async function fetchRssSources(baseUrl: string): Promise<RssSourceItem[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/rss-sources`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取 RSS 订阅源失败"));
  return (await res.json()) as RssSourceItem[];
}

export async function updateRssSources(
  baseUrl: string,
  sources: RssSourceItem[],
): Promise<RssSourceItem[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/rss-sources`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sources }),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "更新 RSS 订阅源失败"));
  return (await res.json()) as RssSourceItem[];
}

export async function collectAndScoreSignals(
  baseUrl: string,
  accountId: string,
  payload: PerceptionCollectRequest,
): Promise<PerceptionCollectResponse> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/perception/collect-and-score`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "多源感知采集评分失败"));
  return (await res.json()) as PerceptionCollectResponse;
}

export async function fetchAccountSignals(
  baseUrl: string,
  accountId: string,
): Promise<CandidateSignal[]> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/signals`,
  );
  if (!res.ok) throw new Error(await parseApiError(res, "读取账号候选信号失败"));
  return (await res.json()) as CandidateSignal[];
}

export async function fetchAccountLeads(
  baseUrl: string,
  accountId: string,
): Promise<LeadClue[]> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/leads`,
  );
  if (!res.ok) throw new Error(await parseApiError(res, "读取账号潜客线索失败"));
  return (await res.json()) as LeadClue[];
}

export async function evaluateAccount7dMetrics(
  baseUrl: string,
  accountId: string,
  payload: OwnMetricsEvaluateRequest,
): Promise<OwnMetrics7dSnapshot> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/metrics-7d/evaluate`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "近7日数据体检失败"));
  return (await res.json()) as OwnMetrics7dSnapshot;
}

export async function fetchMorningGateBatches(
  baseUrl: string,
  accountId?: string,
): Promise<MorningGateBatch[]> {
  const query = accountId ? `?account_id=${encodeURIComponent(accountId)}` : "";
  const res = await fetch(`${baseUrl}/api/v1/social/morning-gate/batches${query}`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取晨间选题批次失败"));
  return (await res.json()) as MorningGateBatch[];
}

export async function pushMorningGateBatch(
  baseUrl: string,
  accountId: string,
  maxItems = 3,
): Promise<MorningGateBatch> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/morning-gate/push?max_items=${maxItems}`,
    { method: "POST" },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "推送晨间选题批次失败"));
  return (await res.json()) as MorningGateBatch;
}

export async function decideMorningGateBatch(
  baseUrl: string,
  batchId: string,
  payload: MorningGateDecisionRequest,
): Promise<MorningGateBatch> {
  const res = await fetch(
    `${baseUrl}/api/v1/social/morning-gate/${encodeURIComponent(batchId)}/decide`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) throw new Error(await parseApiError(res, "放行拍板决策失败"));
  return (await res.json()) as MorningGateBatch;
}

export async function fetchNotifiersConfig(
  baseUrl: string,
): Promise<NotifiersConfigResponse> {
  const res = await fetch(`${baseUrl}/api/v1/social/notifiers/config`);
  if (!res.ok) throw new Error(await parseApiError(res, "读取通知通道配置失败"));
  return (await res.json()) as NotifiersConfigResponse;
}

export async function updateNotifiersConfig(
  baseUrl: string,
  channels: NotifierChannelUpdate[],
): Promise<NotifiersConfigResponse> {
  const res = await fetch(`${baseUrl}/api/v1/social/notifiers/config`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ channels }),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "更新通知通道配置失败"));
  return (await res.json()) as NotifiersConfigResponse;
}

export async function testNotifiersSend(
  baseUrl: string,
  payload: NotifierTestRequest,
): Promise<NotifierSendResult[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/notifiers/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "发送测试通知失败"));
  return (await res.json()) as NotifierSendResult[];
}

// --- Phase E: LLM Wiki, Mem0, Cards & QA Creator API ---

export async function fetchWikiDocs(
  baseUrl: string,
  accountId: string,
  docType?: string,
): Promise<import("../types/api").WikiDocSummary[]> {
  const url = new URL(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/wiki/docs`);
  if (docType) url.searchParams.set("doc_type", docType);
  const res = await fetch(url.toString());
  if (!res.ok) throw new Error(await parseApiError(res, "获取知识库文档列表失败"));
  return (await res.json()) as import("../types/api").WikiDocSummary[];
}

export async function fetchWikiDocDetail(
  baseUrl: string,
  accountId: string,
  relativePath: string,
): Promise<import("../types/api").WikiDocDetail> {
  const url = new URL(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/wiki/doc`);
  url.searchParams.set("path", relativePath);
  const res = await fetch(url.toString());
  if (!res.ok) throw new Error(await parseApiError(res, "读取知识库文档详情失败"));
  return (await res.json()) as import("../types/api").WikiDocDetail;
}

export async function saveWikiDoc(
  baseUrl: string,
  accountId: string,
  payload: import("../types/api").WikiDocSaveRequest,
  isOperatorHuman = true,
): Promise<import("../types/api").WikiDocDetail> {
  const url = new URL(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/wiki/doc`);
  url.searchParams.set("is_operator_human", String(isOperatorHuman));
  const res = await fetch(url.toString(), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "保存知识库文档失败"));
  return (await res.json()) as import("../types/api").WikiDocDetail;
}

export async function searchWikiDocs(
  baseUrl: string,
  accountId: string,
  query: string,
  limit = 5,
): Promise<import("../types/api").WikiSearchHit[]> {
  const url = new URL(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/wiki/search`);
  url.searchParams.set("q", query);
  url.searchParams.set("limit", String(limit));
  const res = await fetch(url.toString());
  if (!res.ok) throw new Error(await parseApiError(res, "检索知识库失败"));
  return (await res.json()) as import("../types/api").WikiSearchHit[];
}

export async function fetchExternalWikiStatus(
  baseUrl: string,
): Promise<import("../types/api").ExternalWikiStatusResponse> {
  const res = await fetch(`${baseUrl}/api/v1/social/wiki/external/config`);
  if (!res.ok) throw new Error(await parseApiError(res, "获取外部LLM Wiki配置失败"));
  return (await res.json()) as import("../types/api").ExternalWikiStatusResponse;
}

export async function updateExternalWikiConfig(
  baseUrl: string,
  payload: Partial<{
    enabled: boolean;
    base_url: string;
    api_token: string;
    project_id: string;
    timeout_sec: number;
  }>,
): Promise<import("../types/api").ExternalWikiStatusResponse> {
  const res = await fetch(`${baseUrl}/api/v1/social/wiki/external/config`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "更新外部LLM Wiki配置失败"));
  return (await res.json()) as import("../types/api").ExternalWikiStatusResponse;
}

export async function testExternalWikiConnection(
  baseUrl: string,
): Promise<import("../types/api").ExternalWikiHealth> {
  const res = await fetch(`${baseUrl}/api/v1/social/wiki/external/test`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(await parseApiError(res, "测试外部LLM Wiki连接失败"));
  return (await res.json()) as import("../types/api").ExternalWikiHealth;
}

export async function fetchAccountMemories(
  baseUrl: string,
  accountId: string,
  limit = 50,
): Promise<import("../types/api").MemoryItem[]> {
  const url = new URL(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/memories`);
  url.searchParams.set("limit", String(limit));
  const res = await fetch(url.toString());
  if (!res.ok) throw new Error(await parseApiError(res, "获取记忆列表失败"));
  return (await res.json()) as import("../types/api").MemoryItem[];
}

export async function addAccountMemory(
  baseUrl: string,
  accountId: string,
  payload: import("../types/api").MemoryAddRequest,
): Promise<import("../types/api").MemoryItem> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/memories`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "新增记忆失败"));
  return (await res.json()) as import("../types/api").MemoryItem;
}

export async function renderSocialCard(
  baseUrl: string,
  payload: import("../types/api").CardRenderRequest,
): Promise<import("../types/api").CardRenderResult> {
  const res = await fetch(`${baseUrl}/api/v1/social/cards/render`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "渲染社媒卡片失败"));
  return (await res.json()) as import("../types/api").CardRenderResult;
}

export async function checkContentQA(
  baseUrl: string,
  payload: import("../types/api").QACheckRequest,
): Promise<import("../types/api").QACheckResult> {
  const res = await fetch(`${baseUrl}/api/v1/social/qa/check`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "执行独立质检失败"));
  return (await res.json()) as import("../types/api").QACheckResult;
}

export async function createDraftVariants(
  baseUrl: string,
  accountId: string,
  payload: import("../types/api").CreateDraftsRequest,
): Promise<import("../types/api").CreationDraftVariant[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/drafts/create`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "起草多版本内容失败"));
  return (await res.json()) as import("../types/api").CreationDraftVariant[];
}

export async function fetchAccountDrafts(
  baseUrl: string,
  accountId: string,
): Promise<import("../types/api").CreationDraftVariant[]> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/drafts`);
  if (!res.ok) throw new Error(await parseApiError(res, "获取草稿列表失败"));
  return (await res.json()) as import("../types/api").CreationDraftVariant[];
}

// --- Phase F: Controlled Execution & Weekly Review API ---

export async function executePublish(
  baseUrl: string,
  accountId: string,
  payload: import("../types/api").PublishTaskRequest,
): Promise<import("../types/api").PublishExecutionResult> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/publish/execute`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "执行发布失败"));
  return (await res.json()) as import("../types/api").PublishExecutionResult;
}

export async function routeCommentIntent(
  baseUrl: string,
  payload: import("../types/api").CommentRouteRequest,
): Promise<import("../types/api").CommentRoutingDecision> {
  const res = await fetch(`${baseUrl}/api/v1/social/comments/route`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "评论意图分流路由失败"));
  return (await res.json()) as import("../types/api").CommentRoutingDecision;
}

export async function generateWeeklyReview(
  baseUrl: string,
  accountId: string,
): Promise<import("../types/api").WeeklyReviewReport> {
  const res = await fetch(`${baseUrl}/api/v1/social/accounts/${encodeURIComponent(accountId)}/weekly-review/generate`, {
    method: "POST",
  });
  if (!res.ok) throw new Error(await parseApiError(res, "生成周度复盘报告失败"));
  return (await res.json()) as import("../types/api").WeeklyReviewReport;
}

export async function applyWeeklyReview(
  baseUrl: string,
  payload: import("../types/api").WeeklyReviewApplyRequest,
): Promise<boolean> {
  const res = await fetch(`${baseUrl}/api/v1/social/weekly-review/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(await parseApiError(res, "应用周度复盘反写失败"));
  const data = (await res.json()) as { success: boolean };
  return data.success;
}

