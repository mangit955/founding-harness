import { type KeyboardEvent, type PointerEvent, useCallback, useRef, useState } from "react";

import { useGlass } from "./refraction";

type Phase = "idle" | "dragging" | "working" | "done";

type Props = {
  label: string;
  workingLabel: string;
  doneLabel: string;
  disabled?: boolean;
  onConfirm: () => Promise<boolean>;
};

const THUMB = 48;
const INSET = 4;
const COMMIT_AT = 0.9;

export function SlideToConfirm({ label, workingLabel, doneLabel, disabled = false, onConfirm }: Props) {
  const track = useRef<HTMLDivElement>(null);
  const start = useRef<number | null>(null);
  const [offset, setOffset] = useState(0);
  const [phase, setPhase] = useState<Phase>("idle");
  const trackGlass = useGlass<HTMLDivElement>({ bend: 34, blur: 7, rim: 22 });
  const thumbGlass = useGlass<HTMLButtonElement>({ bend: 40, blur: 1, rim: 20 });

  const attachTrack = useCallback(
    (element: HTMLDivElement | null) => {
      track.current = element;
      trackGlass(element);
    },
    [trackGlass],
  );

  const travel = () => (track.current ? Math.max(0, track.current.offsetWidth - THUMB - INSET * 2) : 0);

  const confirm = async () => {
    setOffset(travel());
    setPhase("working");
    const ok = await onConfirm();
    setPhase(ok ? "done" : "idle");
    if (!ok) setOffset(0);
  };

  const down = (event: PointerEvent<HTMLButtonElement>) => {
    if (disabled || phase !== "idle") return;
    start.current = event.clientX - offset;
    event.currentTarget.setPointerCapture(event.pointerId);
    setPhase("dragging");
  };

  const move = (event: PointerEvent<HTMLButtonElement>) => {
    if (start.current === null) return;
    setOffset(Math.max(0, Math.min(travel(), event.clientX - start.current)));
  };

  const release = (commit: boolean) => {
    if (start.current === null) return;
    start.current = null;
    if (commit && travel() > 0 && offset >= travel() * COMMIT_AT) void confirm();
    else {
      setOffset(0);
      setPhase("idle");
    }
  };

  const key = (event: KeyboardEvent<HTMLButtonElement>) => {
    if ((event.key === "Enter" || event.key === " ") && phase === "idle" && !disabled) {
      event.preventDefault();
      void confirm();
    }
  };

  const text = phase === "working" ? workingLabel : phase === "done" ? doneLabel : label;
  const fade = phase === "dragging" ? Math.max(0, 1 - (offset / Math.max(travel(), 1)) * 1.2) : 1;

  return (
    <div
      ref={attachTrack}
      className={`glass glass-frost relative flex h-14 items-center justify-center overflow-hidden rounded-full text-[14.5px] font-medium select-none ${
        phase === "done" ? "!bg-mint/12 text-mint-text" : "text-fog"
      } ${disabled ? "opacity-50" : ""}`}
    >
      <span className="pl-10" style={{ opacity: fade }} aria-live="polite">
        {text}
      </span>
      <button
        ref={thumbGlass}
        type="button"
        aria-label={label}
        disabled={disabled || phase === "working" || phase === "done"}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={() => release(true)}
        onPointerCancel={() => release(false)}
        onKeyDown={key}
        className={`glass absolute top-1 left-1 grid size-12 cursor-grab touch-none place-items-center rounded-full !bg-white/85 active:cursor-grabbing ${
          phase === "dragging" ? "" : "slide-x"
        }`}
        style={{ transform: `translateX(${offset}px)${phase === "dragging" ? " scale(1.1)" : ""}` }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#111113" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M9 6l6 6-6 6" />
        </svg>
      </button>
    </div>
  );
}
