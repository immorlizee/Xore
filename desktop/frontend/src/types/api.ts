/// <reference types="vite/client" />

/**
 * Shared TypeScript API contracts aligned with backend/app/schemas/.
 */

export type DevicePlatform = "android" | "ios";
export type DeviceState = "device" | "offline" | "unauthorized" | "unknown";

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
  model: string | null;
  product: string | null;
  device: string | null;
  transport_id: string | null;
  resolution: string | null;
  android_version: string | null;
  alias: string | null;
  portal: PortalStatus | null;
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
