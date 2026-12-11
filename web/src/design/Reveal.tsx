import { type CSSProperties, useEffect, useRef, useState } from "react";

const MAX_STAGGERED_WORDS = 160;

export function Reveal({ text, animate }: { text: string; animate: boolean }) {
  if (!animate) return <>{text}</>;
  return (
    <>
      {text.split(/(\s+)/).map((part, index) =>
        /^\s+$/.test(part) || part === "" ? (
          part
        ) : (
          <span
            key={index}
            className="word"
            style={{ "--w": Math.min(index / 2, MAX_STAGGERED_WORDS) } as CSSProperties}
          >
            {part}
          </span>
        ),
      )}
    </>
  );
}

export function useArrivalIndex(count: number): number {
  const seen = useRef(count);
  const [arrived, setArrived] = useState(-1);
  useEffect(() => {
    if (count > seen.current) setArrived(count - 1);
    seen.current = count;
  }, [count]);
  return arrived;
}
