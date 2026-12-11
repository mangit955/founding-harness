import { type ButtonHTMLAttributes, type HTMLAttributes, type Ref, forwardRef, useCallback } from "react";

import { type GlassOptions, useGlass } from "./refraction";

type Tone = "clear" | "ink" | "t3";

const TONE: Record<Tone, string> = { clear: "", ink: "glass-ink", t3: "glass-t3" };

export const glassButton = "glass press inline-flex h-10 items-center justify-center gap-2 rounded-full px-4 text-[13.5px] font-medium";

function assign<T>(ref: Ref<T> | undefined, value: T | null) {
  if (typeof ref === "function") ref(value);
  else if (ref) (ref as { current: T | null }).current = value;
}

export function useMergedRef<T>(outer: Ref<T> | undefined, inner: ((value: T | null) => void) | undefined) {
  return useCallback(
    (value: T | null) => {
      assign(outer, value);
      inner?.(value);
    },
    [outer, inner],
  );
}

type GlassButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; glass?: GlassOptions };

export const GlassButton = forwardRef<HTMLButtonElement, GlassButtonProps>(function GlassButton(
  { tone = "clear", glass, className = "", type = "button", ...rest },
  ref,
) {
  const refract = useGlass<HTMLButtonElement>({ bend: 14, ...glass });
  const merged = useMergedRef(ref, tone === "clear" ? refract : undefined);
  return (
    <button
      ref={merged}
      type={type}
      className={`${glassButton} ${TONE[tone]} ${className}`}
      {...rest}
    />
  );
});

type GlassPanelProps = HTMLAttributes<HTMLDivElement> & { glass?: GlassOptions };

export const GlassSurface = forwardRef<HTMLDivElement, GlassPanelProps>(function GlassSurface(
  { glass, className = "", ...rest },
  ref,
) {
  const refract = useGlass<HTMLDivElement>(glass);
  const merged = useMergedRef(ref, refract);
  return <div ref={merged} className={`glass glass-frost ${className}`} {...rest} />;
});
