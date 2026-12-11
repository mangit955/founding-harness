import { useCountUp } from "./motion";

export function CountUp({ value }: { value: number }) {
  const shown = useCountUp(value);
  return (
    <span className="tnum">
      {shown.toLocaleString("en-US", { maximumFractionDigits: 0 })}
    </span>
  );
}
