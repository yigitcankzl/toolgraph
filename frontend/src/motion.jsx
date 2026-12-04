// Shared one-shot motion helpers (see DESIGN.md, Motion). Each plays once, never hides content for longer than
// about a second, and shows the final state at once when the reader asks for reduced motion.
import { useEffect, useRef, useState } from "react";

export const reducedMotion = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

// true once the element's top has risen above 60% of the window's height, so most of it is in view even when it is
// taller than the window (at once with reduced motion or without IntersectionObserver); the element may mount after
// the hook (a section that renders once its data arrives)
export function useSeenOnce(ref) {
  const [seen, setSeen] = useState(() => reducedMotion() || typeof IntersectionObserver !== "function");
  const io = useRef(null);
  useEffect(() => {
    if (seen || io.current || !ref.current) return;
    io.current = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.current.disconnect(); } }, { rootMargin: "0px 0px -40% 0px" });
    io.current.observe(ref.current);
  });
  useEffect(() => () => { io.current?.disconnect(); io.current = null; }, []);
  return seen;
}

// 0..1 over ms once start is true (and again each time key changes while started); 1 at once with reduced motion
export function useProgress(start, ms, key) {
  const [k, setK] = useState(() => (reducedMotion() ? 1 : 0));
  const last = useRef(null);
  useEffect(() => {
    if (!start) return;
    if (reducedMotion()) { setK(1); return; }
    if (last.current === key) return;
    last.current = key;
    let raf, t0;
    setK(0);
    const tick = (t) => {
      t0 ??= t;
      const v = Math.min(1, (t - t0) / ms);
      setK(v);
      if (v < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(raf); last.current = null; };
  }, [start, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return k;
}

// A number that counts: the final value keeps its place (and is what a screen reader reads); the running count is
// drawn over it, so nothing around it moves.
export function Count({ value, now }) {
  if (now == null || String(now) === String(value)) return value;
  return (
    <span className="count">
      <span className="count-final">{value}</span>
      <span className="count-now" aria-hidden="true">{now}</span>
    </span>
  );
}
