import { type ButtonHTMLAttributes, type HTMLAttributes, type Ref, forwardRef } from "react";

import { type GlassOptions, useGlass } from "./refraction";

type Tone = "clear" | "ink" | "t3";

const TONE: Record<Tone, string> = { clear: "", ink: "glass-ink", t3: "glass-t3" };

function mergeRefs<T>(...refs: (Ref<T> | undefined)[]) {
  return (value: T | null) => {
    for (const ref of refs) {
      if (typeof ref === "function") ref(value);
      else if (ref) (ref as { current: T | null }).current = value;
    }
  };
}

type GlassButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; glass?: GlassOptions };

export const GlassButton = forwardRef<HTMLButtonElement, GlassButtonProps>(function GlassButton(
  { tone = "clear", glass, className = "", type = "button", ...rest },
  ref,
) {
  const refract = useGlass<HTMLButtonElement>({ bend: 14, ...glass });
  return (
    <button
      ref={mergeRefs(ref, tone === "clear" ? refract : undefined)}
      type={type}
      className={`glass press inline-flex h-10 items-center justify-center gap-2 rounded-full px-4 text-[13.5px] font-medium ${TONE[tone]} ${className}`}
      {...rest}
    />
  );
});

type GlassPanelProps = HTMLAttributes<HTMLDivElement> & { glass?: GlassOptions; frost?: boolean };

export const GlassSurface = forwardRef<HTMLDivElement, GlassPanelProps>(function GlassSurface(
  { glass, frost = true, className = "", ...rest },
  ref,
) {
  const refract = useGlass<HTMLDivElement>(glass);
  return <div ref={mergeRefs(ref, refract)} className={`glass ${frost ? "glass-frost" : ""} ${className}`} {...rest} />;
});
