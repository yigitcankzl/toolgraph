// Shared layout helpers for narrow screens: secondary detail that is open on a wide screen and folded on a phone.
import { useEffect, useState } from "react";

const match = (q) => typeof matchMedia === "function" && matchMedia(q).matches;

// true while the media query matches (follows resizes and rotation)
export function useMedia(query) {
  const [on, setOn] = useState(() => match(query));
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const m = matchMedia(query);
    const f = () => setOn(m.matches);
    f();
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, [query]);
  return on;
}

export const NARROW = "(max-width: 760px)";

// a <details> that starts open on a wide screen and closed on a narrow one; the reader can open or close it either way.
// bare: on a wide screen no <details> at all, the children as they were (the fold exists for phones only)
export function Fold({ summary, children, className = "", bare = false }) {
  const narrow = useMedia(NARROW);
  const [open, setOpen] = useState(!narrow);
  useEffect(() => setOpen(!narrow), [narrow]);
  if (bare && !narrow) return children;
  return (
    <details className={`fold ${className}`} open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{summary}</summary>
      {children}
    </details>
  );
}
