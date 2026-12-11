import { useCallback, useLayoutEffect, useRef, useState } from "react";

import { useGlass } from "./refraction";
import { usePrefersReducedMotion } from "./motion";

type Option<T extends string> = { value: T; label: string };

type Props<T extends string> = {
  label: string;
  options: readonly Option<T>[];
  value: T;
  onChange: (value: T) => void;
};

const TRACK_INSET = 4;

export function GlassTabs<T extends string>({ label, options, value, onChange }: Props<T>) {
  const buttons = useRef(new Map<T, HTMLButtonElement>());
  const lens = useRef<HTMLSpanElement | null>(null);
  const [place, setPlace] = useState<{ x: number; width: number } | null>(null);
  const reduced = usePrefersReducedMotion();
  const refract = useGlass<HTMLSpanElement>({ bend: 18, blur: 1.5, rim: 12 });
  const attachLens = useCallback(
    (element: HTMLSpanElement | null) => {
      lens.current = element;
      refract(element);
    },
    [refract],
  );

  useLayoutEffect(() => {
    const measure = () => {
      const selected = buttons.current.get(value);
      if (selected) setPlace({ x: selected.offsetLeft - TRACK_INSET, width: selected.offsetWidth });
    };
    measure();
    const observer = new ResizeObserver(measure);
    for (const button of buttons.current.values()) observer.observe(button);
    return () => observer.disconnect();
  }, [value, options]);

  const choose = (next: T) => {
    if (next === value) return;
    if (!reduced) {
      lens.current?.animate([{ scale: "1 1" }, { scale: "1.12 0.9" }, { scale: "1 1" }], {
        duration: 520,
        easing: "cubic-bezier(.22,1,.36,1)",
      });
    }
    onChange(next);
  };

  const step = (from: number, by: number) => {
    const next = options[(from + by + options.length) % options.length];
    if (next) {
      choose(next.value);
      buttons.current.get(next.value)?.focus();
    }
  };

  return (
    <div
      role="tablist"
      aria-label={label}
      className="relative inline-flex rounded-full bg-black/[0.045] p-1 shadow-[inset_0_0_0_0.5px_rgb(0_0_0/0.04)] dark:bg-white/[0.03] dark:shadow-[inset_0_0_0_0.5px_rgb(255_255_255/0.08)]"
    >
      {place && (
        <span
          ref={attachLens}
          aria-hidden="true"
          className="glass lens absolute top-1 left-1 h-8 rounded-full !bg-white/80 dark:!bg-white/10"
          style={{ width: place.width, transform: `translateX(${place.x}px)` }}
        />
      )}
      {options.map((option, index) => (
        <button
          key={option.value}
          ref={(element) => {
            if (element) buttons.current.set(option.value, element);
            else buttons.current.delete(option.value);
          }}
          type="button"
          role="tab"
          aria-selected={option.value === value}
          tabIndex={option.value === value ? 0 : -1}
          onClick={() => choose(option.value)}
          onKeyDown={(event) => {
            if (event.key === "ArrowRight") step(index, 1);
            if (event.key === "ArrowLeft") step(index, -1);
          }}
          className="relative z-10 h-8 rounded-full px-4 text-[13.5px] font-medium text-ink-3 transition-colors duration-300 aria-selected:text-ink dark:text-fog dark:aria-selected:text-snow"
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
