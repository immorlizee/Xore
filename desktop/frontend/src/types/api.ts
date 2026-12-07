/// <reference types="vite/client" />

/**
 * Shared TypeScript API contracts aligned with backend/app/schemas/.
 */

export type DevicePlatform = "android" | "ios";
export type DeviceState = "device" | "offline" | "unauthorized" | "unknown";
export type DeviceConnectionType = "usb" | "lan_wireless" | "tailscale_wireless";

export interface PortalStatus {
  installed: boolean;
  package_name: string | null;
  accessibility_enabled: boolean;
  running: boolean;
  detail: string | null;
}

export interface DeviceInfo {
  serial: string;
  platform?: DevicePlatform;
  state: DeviceState;
  connection_type?: DeviceConnectionType;
  remote_addr?: string | null;
  model: string | null;
  product: string | null;
  device: string | null;
  transport_id: string | null;
  resolution: string | null;
  android_version: string | null;
  alias: string | null;
  portal: PortalStatus | null;
  transport?: DeviceTransportStatus | null;
}

export type TransportChannel = "auto" | "dd_remote_virtual" | "scrcpy_adb";

export interface VirtualDisplayInfo {
  display_id: number;
  name: string | null;
  owner_package: string | null;
  width: number | null;
  height: number | null;
  density_dpi: number | null;
  state: string | null;
}

export interface DeviceTransportConfig {
  preferred_mode: TransportChannel;
  host: string | null;
  port: number;
  use_adb_forward: boolean;
  bound_display_id: number | null;
  pinned_spki_sha256: string | null;
  has_token: boolean;
  has_unlock_grant: boolean;
}

export interface DeviceTransportStatus {
  device_serial: string;
  preferred_mode: TransportChannel;
  active_channel: TransportChannel;
  sdk_int: number | null;
  android_13_plus: boolean;
  screen_locked: boolean;
  dd_remote_installed: boolean;
  dd_remote_reachable: boolean;
  dd_remote_paired: boolean;
  dd_remote_unlocked: boolean;
  dd_remote_endpoint: string | null;
  spki_sha256: string | null;
  active_display_id: number;
  active_resolution: string | null;
  virtual_displays: VirtualDisplayInfo[];
  fallback_active: boolean;
  fallback_reason: string | null;
  detail: string;
  config: DeviceTransportConfig;
}

export interface TransportConfigureRequest {
  preferred_mode: TransportChannel;
  host?: string | null;
  port?: number;
  use_adb_forward?: boolean;
  bound_display_id?: number | null;
}

export interface DDRemotePairRequest {
  code: string;
  host?: string | null;
  port?: number;
  use_adb_forward?: boolean;
  expected_spki_sha256?: string | null;
  client_name?: string;
}

export interface DDRemoteUnlockRequest {
  password: string;
}

export interface VirtualDisplayLaunchRequest {
  component_or_package: string;
}

export interface TransportActionResponse {
  success: boolean;
  message: string;
  status: DeviceTransportStatus;
}

export type TailscaleAuthMode = "system_cli" | "embedded_tsnet";

export interface TailscaleConfig {
  enabled: boolean;
  prefer_lan_direct: boolean;
  adb_over_tailscale: boolean;
  auth_mode: TailscaleAuthMode;
  default_adb_port: number;
  cli_path: string | null;
}

export interface TailscalePeerInfo {
  hostname: string;
  dns_name: string | null;
  os: string | null;
  tailscale_ips: string[];
  cur_addr: string | null;
  online: boolean;
  is_android: boolean;
  recommended_adb_target: string | null;
}

export interface TailscaleStatus {
  enabled: boolean;
  cli_installed: boolean;
  backend_state: string;
  ready: boolean;
  degraded: boolean;
  self_hostname: string | null;
  self_ips: string[];
  auth_url: string | null;
  health_warnings: string[];
  peers: TailscalePeerInfo[];
  guidance: string;
}

export type WirelessDiscoverySource =
  | "mdns_connect"
  | "mdns_pairing"
  | "tailscale_peer"
  | "usb_wlan";

export interface DiscoveredWirelessEndpoint {
  name: string;
  address: string;
  host: string;
  port: number;
  source: WirelessDiscoverySource;
  requires_pairing: boolean;
  already_connected: boolean;
  usb_serial: string | null;
  detail: string | null;
}

export interface WirelessPairRequest {
  address: string;
  pairing_code: string;
}

export interface WirelessConnectRequest {
  address: string;
}

export interface WirelessDisconnectRequest {
  address?: string | null;
}

export interface WirelessTcpipRequest {
  port?: number;
  auto_connect?: boolean;
}

export interface WirelessActionResponse {
  success: boolean;
  address: string | null;
  message: string;
  raw_output: string | null;
}

export interface ScrcpyConfig {
  max_size: number; // 0 = auto/original
  max_fps: number; // 0 = follow device
  bit_rate: string; // e.g. "2M", "4M", "8M"
  video_codec: "h264" | "h265";
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  adb_available: boolean;
  connected_devices: number;
  timestamp: string;
}

export type ActionType =
  | "click"
  | "long_press"
  | "swipe"
  | "input"
  | "keyevent"
  | "wait"
  | "think"
  | "hint"
  | "done"
  | "error";

export interface Bounds {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface Point {
  x: number;
  y: number;
}

export interface ActionEvent {
  task_id: string;
  device_serial: string;
  step: number;
  action_type: ActionType;
  description: string;
  point: Point | null;
  end_point: Point | null;
  bounds: Bounds | null;
  text: string | null;
  duration_ms: number | null;
  timestamp: string;
}

export type TaskStatus =
  | "pending"
  | "running"
  | "paused"
  | "completed"
  | "failed"
  | "stopped";

export type EngineMode = "auto" | "mobilerun" | "ui_tars";

export interface TaskRequest {
  device_serial: string;
  instruction: string;
  engine?: EngineMode;
  max_steps?: number;
  use_memory?: boolean;
}

export interface TaskResponse {
  task_id: string;
  device_serial: string;
  instruction: string;
  engine: string;
  status: TaskStatus;
  memory_hits: number;
  created_at: string;
}

export interface EngineStatusInfo {
  engine: string;
  available: boolean;
  provider: string | null;
  model: string | null;
  detail: string;
}

export interface ActionMemoryEntry {
  memory_id: string;
  app_package: string;
  instruction: string;
  steps_summary: string[];
  human_hints: string[];
  engine_used: string;
  hit_count: number;
  success_count: number;
  created_at: string;
  updated_at: string;
}

export interface SystemMetrics {
  cpuPercent: number;
  memoryUsedGb: number;
  memoryTotalGb: number;
}

export interface XoreDesktopBridge {
  getBackendUrl: () => Promise<string>;
  getSystemMetrics: () => Promise<SystemMetrics>;
  toggleFullscreen: () => Promise<boolean>;
  onBackendLog: (callback: (line: string) => void) => () => void;
}

declare global {
  interface Window {
    xore?: XoreDesktopBridge;
  }
}
