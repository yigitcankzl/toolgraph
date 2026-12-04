import { useState } from "react";
import "./Nav.css";

const REPO = "https://github.com/yigitcankzl/toolgraph";
const LINKS = [
  ["How it works", "#how-it-works"],
  ["Real runs", "#demo"],
  ["Try it", "#try-it"],
  ["Explorer", "/explorer"],
  ["GitHub", REPO],
];

// Three stations on one line: the route mark used in the nav and the footer.
export function Glyph() {
  return (
    <svg className="glyph" width="22" height="14" viewBox="0 0 22 14" aria-hidden="true">
      <path d="M3 11h5l6-8h5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      <circle cx="3" cy="11" r="2.5" fill="currentColor" />
      <circle cx="11" cy="7" r="2" fill="var(--ink)" stroke="currentColor" strokeWidth="1.5" />
      <circle cx="19" cy="3" r="2.5" fill="currentColor" />
    </svg>
  );
}

export default function Nav() {
  const [open, setOpen] = useState(false);
  return (
    <header className="nav">
      <div className="wrap nav-bar">
        <a className="nav-logo" href="#top" aria-label="Toolgraph, back to top">
          <Glyph />
          <span>Toolgraph</span>
        </a>
        <button className="nav-toggle" aria-expanded={open} aria-controls="nav-menu" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Menu"}
        </button>
        <nav id="nav-menu" className={open ? "nav-menu open" : "nav-menu"} aria-label="Main">
          <ul>
            {LINKS.map(([label, href]) => (
              <li key={href}><a href={href} onClick={() => setOpen(false)}>{label}</a></li>
            ))}
          </ul>
          <a className="btn btn-ghost nav-cta" href={`${REPO}#readme`}>Run it locally</a>
        </nav>
      </div>
    </header>
  );
}
