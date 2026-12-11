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

// --- Phase C: Five-Layer Supervisory Social Ops Governance Contracts ---

export type SocialPlatform = "xiaohongshu" | "douyin" | "xianyu";
export type ApprovalMode = "manual_approval" | "controlled_auto";
export type TaskCategory =
  | "publish"
  | "reply_comment"
  | "collect_signal"
  | "maintenance"
  | "complaint_after_sales";

export type CircuitBreakerStateEnum =
  | "healthy"
  | "publish_paused"
  | "auto_interaction_paused"
  | "full_locked";

export type CircuitTripReason =
  | "consecutive_failures"
  | "captcha_or_warning"
  | "metrics_drop_40pct"
  | "manual_emergency";

export interface ElizaStyleConfig {
  all: string[];
  post: string[];
  chat: string[];
}

export interface ElizaMessageTurn {
  user: string;
  text: string;
}

export interface ElizaCharacterProfile {
  name: string;
  bio: string[];
  lore: string[];
  topics: string[];
  adjectives: string[];
  post_examples: string[];
  message_examples: ElizaMessageTurn[][];
  style: ElizaStyleConfig;
}

export interface ComplianceChannelPolicy {
  prefer_official_api: boolean;
  official_api_configured: boolean;
  forbid_web_cookie_spoofing: boolean;
  max_publish_retries: number;
  forbid_cross_account_auto_comment: boolean;
}

export interface RateLimitAndQuietPolicy {
  max_posts_per_day: number;
  max_replies_per_hour: number;
  max_replies_per_day: number;
  max_likes_per_day: number;
  max_collect_runs_per_day: number;
  quiet_hours_start: string;
  quiet_hours_end: string;
  jitter_min_seconds: number;
  jitter_max_seconds: number;
}

export interface AccountConstitution {
  account_id: string;
  version: number;
  character: ElizaCharacterProfile;
  absolute_taboos: string[];
  competitor_blacklist: string[];
  forbidden_promises: string[];
  custom_banned_words: string[];
  compliance_channel: ComplianceChannelPolicy;
  rate_limit: RateLimitAndQuietPolicy;
  updated_at: string;
}

export interface AccountDeviceBinding {
  device_serial: string | null;
  exclusive_dedicated: boolean;
  preferred_display_id: number;
}

export interface TimeSlotRule {
  slot_id: string;
  account_id: string;
  device_serial: string;
  start_time: string;
  end_time: string;
  cooldown_minutes: number;
  enabled: boolean;
}

export interface SocialAccount {
  account_id: string;
  platform: SocialPlatform;
  handle: string;
  display_name: string;
  niche: string;
  enabled: boolean;
  binding: AccountDeviceBinding;
  approval_modes: Record<TaskCategory, ApprovalMode>;
  workspace_path: string | null;
  constitution_version: number;
  created_at: string;
  updated_at: string;
}

export interface SocialAccountCreateRequest {
  account_id?: string | null;
  platform: SocialPlatform;
  handle: string;
  display_name: string;
  niche?: string;
  device_serial?: string | null;
  exclusive_dedicated?: boolean;
}

export interface SocialAccountUpdateRequest {
  handle?: string;
  display_name?: string;
  niche?: string;
  enabled?: boolean;
}

export interface AccountBindingUpdateRequest {
  device_serial: string | null;
  exclusive_dedicated?: boolean;
  preferred_display_id?: number;
}

export interface ComplianceValidateResponse {
  passed: boolean;
  violations: string[];
  system_prompt_preview: string;
}

export interface AuditLogCreateRequest {
  device_serial?: string;
  account_id: string;
  platform: SocialPlatform;
  task_id: string;
  task_category: TaskCategory;
  agent_name: string;
  constitution_version?: number;
  rule_triggered?: string;
  input_summary?: string;
  output_summary?: string;
  confidence?: number;
  approval_mode?: ApprovalMode;
  approved_by?: string | null;
  status?: string;
}

export interface AuditLogEntry {
  audit_id: string;
  timestamp: string;
  device_serial: string;
  account_id: string;
  platform: SocialPlatform;
  task_id: string;
  task_category: TaskCategory;
  agent_name: string;
  constitution_version: number;
  rule_triggered: string;
  input_summary: string;
  output_summary: string;
  confidence: number;
  approval_mode: ApprovalMode;
  approved_by: string | null;
  status: string;
}

export interface CircuitBreakerStatus {
  account_id: string;
  state: CircuitBreakerStateEnum;
  consecutive_failures: number;
  trip_reason: CircuitTripReason | null;
  trip_detail: string | null;
  tripped_at: string | null;
  requires_manual_reset: boolean;
  last_reset_by: string | null;
  last_reset_reason: string | null;
  last_reset_at: string | null;
}

export interface CircuitBreakerTripRequest {
  reason: CircuitTripReason;
  detail: string;
  device_serial?: string;
  metrics_drop_pct?: number | null;
}

export interface CircuitBreakerResetRequest {
  operator_name: string;
  reason: string;
}

export interface SchedulerStatus {
  paused: boolean;
  active_locks: Record<string, string>;
  last_platform_switch_at: Record<string, string>;
  slots: TimeSlotRule[];
  total_accounts: number;
  tripped_accounts: number;
}

export interface SlotCheckRequest {
  account_id: string;
  device_serial: string;
  now_hhmm?: string | null;
}

export interface SlotCheckResponse {
  allowed: boolean;
  reason: string;
  active_holder_account_id: string | null;
  cooldown_remaining_seconds: number;
}

export interface ExtensionSlotInfo {
  slot_key: string;
  name: string;
  category: string;
  ready: boolean;
  provider: string;
  detail: string;
}

export interface ExtensionsStatusResponse {
  workspace_dynamic_exec_allowed: boolean;
  slots: ExtensionSlotInfo[];
}

// --- Phase D (M2): Read-Only Perception, RapidOCR Digest, 4D Scorer & Morning Gate ---

export type SignalSourceType =
  | "device_screen_readonly"
  | "rss_feed"
  | "hot_rank"
  | "manual_seed";

export type SignalDecisionStatus =
  | "pending_score"
  | "vetoed"
  | "queued_for_gate"
  | "approved_for_production"
  | "skipped";

export type LeadIntentType =
  | "purchase_inquiry"
  | "pain_point"
  | "comparison"
  | "other";

export type NotifierPlatform = "feishu" | "dingtalk" | "telegram";

export interface OCRTextLine {
  text: string;
  confidence: number;
  center_x: number;
  center_y: number;
  box: number[][];
}

export interface ExtractedCommentItem {
  comment_id: string;
  author: string;
  content: string;
  like_count: number;
  intent: LeadIntentType;
  matched_keywords: string[];
  fingerprint: string;
}

export interface ScreenPostDigest {
  device_serial: string;
  platform: SocialPlatform;
  title: string;
  author: string;
  body_summary: string;
  hashtags: string[];
  likes_count: number;
  collects_count: number;
  comments_count: number;
  risk_warning_detected: boolean;
  risk_warning_detail: string | null;
  extracted_comments: ExtractedCommentItem[];
  ocr_line_count: number;
  tree_node_count: number;
  ocr_elapsed_ms: number;
  active_provider: string;
  llm_context_preview: string;
}

export interface OCRRuntimeStatus {
  available: boolean;
  using_cuda: boolean;
  active_provider: string;
  providers: string[];
  fallback_reason: string | null;
}

export interface OwnMetricsEvaluateRequest {
  current_7d_avg_views: number;
  baseline_7d_avg_views: number;
  current_7d_interaction_rate?: number;
  baseline_7d_interaction_rate?: number;
  raw_screen_text?: string | null;
}

export interface OwnMetrics7dSnapshot {
  account_id: string;
  current_7d_avg_views: number;
  baseline_7d_avg_views: number;
  views_drop_pct: number;
  current_7d_interaction_rate: number;
  baseline_7d_interaction_rate: number;
  interaction_drop_pct: number;
  max_drop_pct: number;
  tripped_circuit_breaker: boolean;
  evaluated_at: string;
}

export interface RssSourceItem {
  source_id: string;
  name: string;
  url: string;
  niche_tags: string[];
  enabled: boolean;
}

export interface ManualSeedSignalInput {
  title: string;
  summary?: string;
  source_url?: string;
  tags?: string[];
  raw_comments?: string[];
  engagement_score?: number;
}

export interface PerceptionCollectRequest {
  include_device_screen?: boolean;
  scroll_comment_pages?: number;
  include_rss?: boolean;
  include_builtin_hot_rank?: boolean;
  manual_seeds?: ManualSeedSignalInput[];
  score_threshold?: number;
  now_hhmm?: string | null;
}

export interface ScoreDimensions {
  persona_fit: number;
  controversy_safety: number;
  timeliness: number;
  commercial_relevance: number;
}

export interface TopicScoreCard {
  dimensions: ScoreDimensions;
  total_score: number;
  threshold: number;
  passed: boolean;
  hard_vetoed: boolean;
  verdict_reason: string;
  suggested_angles: string[];
  scorer_engine: string;
}

export interface CandidateSignal {
  signal_id: string;
  account_id: string;
  platform: SocialPlatform;
  source_type: SignalSourceType;
  source_name: string;
  source_url: string;
  title: string;
  summary: string;
  hashtags: string[];
  metrics_preview: Record<string, number>;
  pain_points: string[];
  status: SignalDecisionStatus;
  score_card: TopicScoreCard | null;
  collected_at: string;
  decided_by: string | null;
  decided_at: string | null;
}

export interface LeadClue {
  lead_id: string;
  account_id: string;
  platform: SocialPlatform;
  source_signal_id: string;
  source_title: string;
  author_handle: string;
  comment_text: string;
  intent: LeadIntentType;
  matched_keywords: string[];
  auto_reply_forbidden: boolean;
  created_at: string;
}

export interface PerceptionCollectResponse {
  account_id: string;
  collected_count: number;
  passed_count: number;
  vetoed_count: number;
  new_leads_count: number;
  circuit_tripped: boolean;
  screen_digest: ScreenPostDigest | null;
  signals: CandidateSignal[];
  new_leads: LeadClue[];
}

export interface MorningGateItem {
  option_index: number;
  signal_id: string;
  title: string;
  total_score: number;
  recommend_reason: string;
  suggested_angles: string[];
  source_name: string;
  approved: boolean;
}

export interface MorningGateBatch {
  batch_id: string;
  account_id: string;
  platform: SocialPlatform;
  display_name: string;
  items: MorningGateItem[];
  status: string;
  selected_indices: number[];
  operator_reply: string | null;
  decided_by: string | null;
  notified_channels: string[];
  created_at: string;
  decided_at: string | null;
}

export interface MorningGateDecisionRequest {
  reply_text: string;
  operator_name?: string;
  source_channel?: string;
}

export interface NotifierChannelUpdate {
  platform: NotifierPlatform;
  enabled: boolean;
  webhook_url?: string | null;
  secret?: string | null;
  bot_token?: string | null;
  chat_id?: string | null;
}

export interface NotifierChannelPublicView {
  platform: NotifierPlatform;
  enabled: boolean;
  configured: boolean;
  masked_target: string;
  has_secret: boolean;
  chat_id: string;
}

export interface NotifiersConfigResponse {
  channels: NotifierChannelPublicView[];
}

export interface NotifierSendResult {
  channel: string;
  delivered: boolean;
  detail: string;
}

export interface NotifierTestRequest {
  platform?: NotifierPlatform | null;
  message?: string;
}

export interface TrayDaemonState {
  supported: boolean;
  closeToTray: boolean;
  openAtLogin: boolean;
  schedulerPaused: boolean;
  alertCount: number;
}

export interface XoreDesktopBridge {
  getBackendUrl: () => Promise<string>;
  getSystemMetrics: () => Promise<SystemMetrics>;
  toggleFullscreen: () => Promise<boolean>;
  onBackendLog: (callback: (line: string) => void) => () => void;
  getTrayState?: () => Promise<TrayDaemonState>;
  setCloseToTray?: (enabled: boolean) => Promise<TrayDaemonState>;
  setOpenAtLogin?: (enabled: boolean) => Promise<TrayDaemonState>;
  syncTrayAlertState?: (payload: {
    schedulerPaused: boolean;
    alertCount: number;
    notifyMessage?: string;
  }) => Promise<TrayDaemonState>;
}

declare global {
  interface Window {
    xore?: XoreDesktopBridge;
  }
}
