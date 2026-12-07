import type { ActionEvent } from "../types/api";

interface ActionOverlayProps {
  resolution: string | null;
  activeEvent: ActionEvent | null;
}

function parseResolution(resolution: string | null): { width: number; height: number } {
  if (!resolution) return { width: 1080, height: 2400 };
  const parts = resolution.toLowerCase().split("x");
  const w = Number(parts[0]);
  const h = Number(parts[1]);
  if (Number.isFinite(w) && Number.isFinite(h) && w > 0 && h > 0) {
    return { width: w, height: h };
  }
  return { width: 1080, height: 2400 };
}

/**
 * Independent transparent SVG overlay for rendering Mobilerun AI action highlights:
 * - Bounding box highlight
 * - Click / long-press ripple
 * - Swipe trajectory arrow
 */
export function ActionOverlay({ resolution, activeEvent }: ActionOverlayProps) {
  if (!activeEvent) return null;
  const { width, height } = parseResolution(resolution);
  const { bounds, point, end_point: endPoint, action_type: actionType } = activeEvent;

  return (
    <svg
      className="pointer-events-none absolute inset-0 h-full w-full"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="xMidYMid meet"
    >
      <defs>
        <marker
          id="xore-swipe-arrow"
          markerWidth="10"
          markerHeight="10"
          refX="6"
          refY="3"
          orient="auto"
        >
          <path d="M0,0 L0,6 L9,3 z" fill="#2563EB" />
        </marker>
      </defs>

      {bounds && (
        <rect
          x={bounds.x1}
          y={bounds.y1}
          width={Math.max(4, bounds.x2 - bounds.x1)}
          height={Math.max(4, bounds.y2 - bounds.y1)}
          rx={18}
          fill="rgba(37, 99, 235, 0.14)"
          stroke="#2563EB"
          strokeWidth={8}
        />
      )}

      {actionType === "swipe" && point && endPoint && (
        <line
          x1={point.x}
          y1={point.y}
          x2={endPoint.x}
          y2={endPoint.y}
          stroke="#2563EB"
          strokeWidth={12}
          strokeLinecap="round"
          strokeDasharray="24 14"
          markerEnd="url(#xore-swipe-arrow)"
        />
      )}

      {point && (
        <g>
          <circle
            cx={point.x}
            cy={point.y}
            r={56}
            fill="rgba(37, 99, 235, 0.2)"
            stroke="#3B82F6"
            strokeWidth={6}
            className="animate-ping"
            style={{ transformOrigin: `${point.x}px ${point.y}px` }}
          />
          <circle
            cx={point.x}
            cy={point.y}
            r={22}
            fill="#2563EB"
            stroke="#FFFFFF"
            strokeWidth={6}
          />
        </g>
      )}
    </svg>
  );
}
