import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  Circle,
  Layers,
  Maximize2,
  Power,
  Smartphone,
  Square,
  Wifi,
  WifiOff,
} from "lucide-react";
import type { ActionEvent, DeviceInfo, ScrcpyConfig } from "../types/api";
import { toWsUrl } from "../lib/api";
import { ActionOverlay } from "./ActionOverlay";

interface DeviceScreenCardProps {
  slotIndex: number;
  device: DeviceInfo;
  backendUrl: string;
  scrcpyConfig: ScrcpyConfig;
  selected: boolean;
  onSelect: (serial: string) => void;
  onActionEvent: (event: ActionEvent) => void;
}

function parseRes(res: string | null): { w: number; h: number } {
  if (!res) return { w: 1080, h: 2400 };
  const [w, h] = res.toLowerCase().split("x").map(Number);
  return w > 0 && h > 0 ? { w, h } : { w: 1080, h: 2400 };
}

/**
 * Map a pointer event on an `object-contain` <canvas> to exact Android device coordinates.
 */
function mapPointerToDevice(
  e: React.PointerEvent<HTMLDivElement>,
  canvas: HTMLCanvasElement,
  deviceW: number,
  deviceH: number,
): { x: number; y: number } | null {
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return null;

  const natW = canvas.width || deviceW;
  const natH = canvas.height || deviceH;
  const imgAspect = natW / natH;
  const boxAspect = rect.width / rect.height;

  let renderW = rect.width;
  let renderH = rect.height;
  let offsetX = 0;
  let offsetY = 0;

  if (boxAspect > imgAspect) {
    renderH = rect.height;
    renderW = renderH * imgAspect;
    offsetX = (rect.width - renderW) / 2;
  } else {
    renderW = rect.width;
    renderH = renderW / imgAspect;
    offsetY = (rect.height - renderH) / 2;
  }

  const localX = e.clientX - rect.left - offsetX;
  const localY = e.clientY - rect.top - offsetY;
  if (localX < 0 || localX > renderW || localY < 0 || localY > renderH) {
    return null;
  }

  return {
    x: Math.round((localX / renderW) * deviceW),
    y: Math.round((localY / renderH) * deviceH),
  };
}

function parseAvcCodecFromKeyframe(annexB: Uint8Array): string {
  // Look for 00 00 00 01 67 <profile> <compat> <level>
  for (let i = 0; i + 7 < annexB.length; i++) {
    if (
      annexB[i] === 0 &&
      annexB[i + 1] === 0 &&
      annexB[i + 2] === 0 &&
      annexB[i + 3] === 1 &&
      (annexB[i + 4] & 0x1f) === 7
    ) {
      const hex = (n: number) => n.toString(16).padStart(2, "0").toUpperCase();
      return `avc1.${hex(annexB[i + 5])}${hex(annexB[i + 6])}${hex(annexB[i + 7])}`;
    }
  }
  return "avc1.640020";
}

export function DeviceScreenCard({
  slotIndex,
  device,
  backendUrl,
  scrcpyConfig,
  selected,
  onSelect,
  onActionEvent,
}: DeviceScreenCardProps) {
  const [hasFrame, setHasFrame] = useState(false);
  const [streamConnected, setStreamConnected] = useState(false);
  const [activeEvent, setActiveEvent] = useState<ActionEvent | null>(null);
  const [streamNaturalRes, setStreamNaturalRes] = useState<string | null>(null);
  const screenWsRef = useRef<WebSocket | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const dragStartRef = useRef<{ x: number; y: number; time: number } | null>(null);

  const transport = device.transport ?? null;
  const isVirtualScreen = transport?.active_channel === "dd_remote_virtual";
  const effectiveResolution =
    transport?.active_resolution || device.resolution || streamNaturalRes;

  // Connect to live screen WebSocket (H.264 WebCodecs hardware decoding + auto-reconnect)
  useEffect(() => {
    if (device.state !== "device") return;
    const supportsWebCodecs = typeof VideoDecoder !== "undefined";
    const mode = !isVirtualScreen && supportsWebCodecs ? "h264" : "frame";
    const targetFps = scrcpyConfig.max_fps > 0 ? Math.min(scrcpyConfig.max_fps, 30) : 15;
    const wsUrl = toWsUrl(
      backendUrl,
      `/api/v1/ws/screen/${encodeURIComponent(device.serial)}?fps=${targetFps}&mode=${mode}`,
    );

    let disposed = false;
    let reconnectTimer: number | null = null;
    let ws: WebSocket | null = null;
    let decoder: VideoDecoder | null = null;
    let decoderConfigured = false;
    let frameIndex = 0;

    const drawToCanvas = (source: CanvasImageSource, width: number, height: number) => {
      const canvas = canvasRef.current;
      if (!canvas || width <= 0 || height <= 0) return;
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      const ctx = canvas.getContext("2d");
      if (ctx) {
        ctx.drawImage(source, 0, 0, width, height);
        setHasFrame(true);
      }
      const nextRes = `${width}x${height}`;
      setStreamNaturalRes((prev) => (prev === nextRes ? prev : nextRes));
    };

    const resetDecoder = () => {
      if (decoder && decoder.state !== "closed") {
        try {
          decoder.close();
        } catch {
          // ignore
        }
      }
      decoder = null;
      decoderConfigured = false;
      if (mode === "h264") {
        decoder = new VideoDecoder({
          output: (videoFrame) => {
            drawToCanvas(videoFrame, videoFrame.displayWidth, videoFrame.displayHeight);
            videoFrame.close();
          },
          error: () => {
            decoderConfigured = false;
          },
        });
      }
    };

    const connect = () => {
      if (disposed) return;
      resetDecoder();
      ws = new WebSocket(wsUrl);
      ws.binaryType = "arraybuffer";
      screenWsRef.current = ws;

      ws.onopen = () => {
        if (!disposed) setStreamConnected(true);
      };
      ws.onclose = () => {
        if (disposed) return;
        setStreamConnected(false);
        reconnectTimer = window.setTimeout(connect, 1500);
      };
      ws.onerror = () => {
        ws?.close();
      };
      ws.onmessage = (evt) => {
        if (!(evt.data instanceof ArrayBuffer)) return;
        const bytes = new Uint8Array(evt.data);
        if (bytes.length < 2) return;

        const tag = bytes[0];
        // H.264 Annex-B frame: 0x01 = keyframe (SPS+PPS+IDR), 0x00 = delta frame
        if ((tag === 0x01 || tag === 0x00) && decoder) {
          const nalPayload = bytes.subarray(1);
          if (tag === 0x01 && !decoderConfigured) {
            const codec = parseAvcCodecFromKeyframe(nalPayload);
            try {
              decoder.configure({
                codec,
                optimizeForLatency: true,
              });
              decoderConfigured = true;
            } catch {
              return;
            }
          }
          if (!decoderConfigured || decoder.state !== "configured") return;
          try {
            decoder.decode(
              new EncodedVideoChunk({
                type: tag === 0x01 ? "key" : "delta",
                timestamp: frameIndex++ * 33_333,
                data: nalPayload,
              }),
            );
          } catch {
            // ignore decode glitch until next keyframe
          }
          return;
        }

        // PNG (0x89) or JPEG (0xFF) initial/fallback still frame
        const mime = tag === 0x89 ? "image/png" : "image/jpeg";
        void createImageBitmap(new Blob([bytes], { type: mime }))
          .then((bitmap) => {
            drawToCanvas(bitmap, bitmap.width, bitmap.height);
            bitmap.close();
          })
          .catch(() => {});
      };
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      ws?.close();
      screenWsRef.current = null;
      if (decoder && decoder.state !== "closed") {
        try {
          decoder.close();
        } catch {
          // ignore
        }
      }
    };
  }, [backendUrl, device.serial, device.state, isVirtualScreen, scrcpyConfig.max_fps]);

  // Connect to AI ActionEvent WebSocket
  useEffect(() => {
    if (device.state !== "device") return;
    const ws = new WebSocket(
      toWsUrl(backendUrl, `/api/v1/ws/actions/${encodeURIComponent(device.serial)}`),
    );
    let clearTimer: number | null = null;

    ws.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data as string) as ActionEvent;
        setActiveEvent(parsed);
        onActionEvent(parsed);
        if (clearTimer) window.clearTimeout(clearTimer);
        clearTimer = window.setTimeout(() => setActiveEvent(null), 1800);
      } catch {
        // ignore malformed payload
      }
    };

    return () => {
      if (clearTimer) window.clearTimeout(clearTimer);
      ws.close();
    };
  }, [backendUrl, device.serial, device.state, onActionEvent]);

  const sendControl = (payload: Record<string, unknown>) => {
    const ws = screenWsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
    }
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    onSelect(device.serial);
    const canvas = canvasRef.current;
    if (!canvas) return;
    const { w, h } = parseRes(effectiveResolution);
    const pt = mapPointerToDevice(e, canvas, w, h);
    if (!pt) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragStartRef.current = { ...pt, time: Date.now() };
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    const start = dragStartRef.current;
    dragStartRef.current = null;
    if (!start) return;

    const canvas = canvasRef.current;
    if (!canvas) return;
    const { w, h } = parseRes(effectiveResolution);
    const end = mapPointerToDevice(e, canvas, w, h) ?? { x: start.x, y: start.y };
    const dist = Math.hypot(end.x - start.x, end.y - start.y);

    if (dist < 24) {
      sendControl({ type: "tap", x: end.x, y: end.y });
    } else {
      const durationMs = Math.max(120, Math.min(1200, Date.now() - start.time));
      sendControl({
        type: "swipe",
        x1: start.x,
        y1: start.y,
        x2: end.x,
        y2: end.y,
        duration_ms: durationMs,
      });
    }
  };

  return (
    <div
      onClick={() => onSelect(device.serial)}
      className={`flex flex-col overflow-hidden rounded-xl border bg-white shadow-xs transition ${
        selected
          ? "border-blue-500 ring-2 ring-blue-100"
          : "border-slate-200/80 hover:border-slate-300"
      }`}
    >
      {/* Card Header */}
      <div className="flex shrink-0 items-center justify-between border-b border-slate-100 px-3 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
            分区 {slotIndex + 1}
          </span>
          <span className="truncate text-xs font-semibold text-slate-800">
            {device.alias || device.model || device.serial}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <span
            title={
              transport?.detail ||
              (isVirtualScreen
                ? `DD-Remote 独立虚拟屏 (displayId=${transport?.active_display_id})`
                : "Scrcpy / ADB 物理屏直连通道")
            }
            className={`inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-medium ${
              isVirtualScreen
                ? "bg-violet-50 text-violet-700"
                : "bg-slate-100 text-slate-600"
            }`}
          >
            <Layers className="h-2.5 w-2.5" />
            {isVirtualScreen
              ? `虚拟屏 #${transport?.active_display_id ?? 1}`
              : "Scrcpy"}
          </span>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
              streamConnected
                ? "bg-emerald-50 text-emerald-700"
                : "bg-amber-50 text-amber-700"
            }`}
          >
            {streamConnected ? (
              <>
                <Wifi className="h-2.5 w-2.5" /> 投屏中
              </>
            ) : (
              <>
                <WifiOff className="h-2.5 w-2.5" /> 连接中
              </>
            )}
          </span>
          <button
            type="button"
            title="单机聚焦"
            className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Live Screen + Transparent Overlay (Portrait 1080x2400 / 9:20) */}
      <div
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
        onPointerCancel={() => {
          dragStartRef.current = null;
        }}
        className="relative flex aspect-[9/20] w-full cursor-grab items-center justify-center bg-slate-950 select-none active:cursor-grabbing"
      >
        <canvas
          ref={canvasRef}
          className={`h-full w-full object-contain ${hasFrame ? "block" : "hidden"}`}
        />
        {!hasFrame && (
          <div className="flex flex-col items-center gap-2 text-slate-400">
            <Smartphone className="h-8 w-8 opacity-40" />
            <span className="text-xs">正在加载真机画面...</span>
          </div>
        )}

        <ActionOverlay resolution={effectiveResolution} activeEvent={activeEvent} />
      </div>

      {/* Virtual Android Navigation Bar */}
      <div className="grid shrink-0 grid-cols-4 divide-x divide-slate-200/70 border-t border-slate-100 bg-slate-50/80 text-[11px] font-medium text-slate-600">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            sendControl({ type: "keyevent", keycode: 4 });
          }}
          title="返回上一步 (Back)"
          className="flex items-center justify-center gap-1 py-2 hover:bg-slate-200/70 hover:text-slate-900"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
          <span>返回</span>
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            sendControl({ type: "keyevent", keycode: 3 });
          }}
          title="返回主页 (Home)"
          className="flex items-center justify-center gap-1 py-2 hover:bg-slate-200/70 hover:text-slate-900"
        >
          <Circle className="h-3 w-3" />
          <span>主页</span>
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            sendControl({ type: "keyevent", keycode: 187 });
          }}
          title="打开任务管理 (Recents)"
          className="flex items-center justify-center gap-1 py-2 hover:bg-slate-200/70 hover:text-slate-900"
        >
          <Square className="h-3 w-3" />
          <span>多任务</span>
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            sendControl({ type: "power" });
          }}
          title="电源键（息屏/锁屏时唤醒并进入密码解锁界面，已解锁时息屏）"
          className="flex items-center justify-center gap-1 py-2 hover:bg-slate-200/70 hover:text-slate-900"
        >
          <Power className="h-3 w-3" />
          <span>电源</span>
        </button>
      </div>

      {/* Bottom Status Strip */}
      <div className="flex shrink-0 items-center justify-between border-t border-slate-100 bg-white px-3 py-1.5 text-[11px] text-slate-500">
        <span className="truncate">
          {activeEvent ? activeEvent.description : "支持点击与按住拖动滑动屏幕"}
        </span>
        <span className="shrink-0 font-mono text-[10px] text-slate-400">
          {effectiveResolution || "—"}
          {isVirtualScreen ? ` · d${transport?.active_display_id}` : ""}
        </span>
      </div>
    </div>
  );
}
