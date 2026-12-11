import type { SVGProps } from "react";

const base = {
  width: 16,
  height: 16,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
} as const;

type IconProps = SVGProps<SVGSVGElement>;

export const ArrowUp = (props: IconProps) => (
  <svg {...base} strokeWidth={2.4} {...props}>
    <path d="M12 19V5M5 12l7-7 7 7" />
  </svg>
);

export const Plus = (props: IconProps) => (
  <svg {...base} strokeWidth={2} {...props}>
    <path d="M12 5v14M5 12h14" />
  </svg>
);

export const Check = (props: IconProps) => (
  <svg {...base} strokeWidth={3.5} {...props}>
    <path d="M5 12l5 5 9-10" />
  </svg>
);

export const Grid = (props: IconProps) => (
  <svg {...base} {...props}>
    <rect x="3" y="3" width="7" height="7" rx="2" />
    <rect x="14" y="3" width="7" height="7" rx="2" />
    <rect x="3" y="14" width="7" height="7" rx="2" />
    <rect x="14" y="14" width="7" height="7" rx="2" />
  </svg>
);

export const Bubble = (props: IconProps) => (
  <svg {...base} {...props}>
    <path d="M4 5h16v11H9l-5 4z" />
  </svg>
);

export const Person = (props: IconProps) => (
  <svg {...base} {...props}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 21c1-4 4.5-6 8-6s7 2 8 6" />
  </svg>
);

export const RaiseHand = (props: IconProps) => (
  <svg {...base} {...props}>
    <path d="M12 3v12M6 9l6-6 6 6M4 21h16" />
  </svg>
);

export const Doc = (props: IconProps) => (
  <svg {...base} {...props}>
    <path d="M5 4h10l4 4v12H5z" />
    <path d="M9 12h6M9 16h6" />
  </svg>
);

export const Gear = (props: IconProps) => (
  <svg {...base} {...props}>
    <circle cx="12" cy="12" r="3" />
    <path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2" />
  </svg>
);

export const Back = (props: IconProps) => (
  <svg {...base} strokeWidth={2} {...props}>
    <path d="M15 6l-6 6 6 6" />
  </svg>
);

export const Exit = (props: IconProps) => (
  <svg {...base} {...props}>
    <path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10" />
  </svg>
);

export function Mark({ inverted = false, size = 20 }: { inverted?: boolean; size?: number }) {
  const fill = inverted ? "#fff" : "#111113";
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden="true">
      <rect x="2" y="3" width="11" height="5.5" rx="2.75" fill={fill} />
      <rect x="7" y="11.5" width="11" height="5.5" rx="2.75" fill={fill} opacity={inverted ? 0.45 : 0.35} />
    </svg>
  );
}
