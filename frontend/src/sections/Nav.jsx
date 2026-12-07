import { useEffect, useState } from "react";
import { page } from "../api.js";
import "./Nav.css";

const REPO = "https://github.com/yigitcankzl/toolgraph";
const LINKS = [
  ["Why it acts", "#acts"],
  ["What it knows", "#knows"],
  ["How it works", "#how-it-works"],
  ["Results", "#measured"],
  ["Relate", "#relate"],
  ["Explorer", page("/explorer")],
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

// Light or dark: index.html sets <html data-theme> before paint; the OS decides until the reader picks one here.
export function ThemeToggle() {
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme || "dark");
  useEffect(() => {
    const os = matchMedia("(prefers-color-scheme: light)");
    const follow = () => { if (!localStorage.getItem("theme")) setTheme(os.matches ? "light" : "dark"); };
    os.addEventListener("change", follow);
    return () => os.removeEventListener("change", follow);
  }, []);
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  const light = theme === "light";
  const flip = () => { const t = light ? "dark" : "light"; localStorage.setItem("theme", t); setTheme(t); };
  return (
    <button type="button" className="nav-theme" aria-label="Light theme" aria-pressed={light} title={light ? "Switch to dark" : "Switch to light"} onClick={flip}>
      <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
        {light
          ? <path d="M13.5 9.5A5.5 5.5 0 1 1 6.5 2.5a4.5 4.5 0 0 0 7 7z" strokeLinejoin="round" />
          : <><circle cx="8" cy="8" r="3" /><path d="M8 1v1.5M8 13.5V15M1 8h1.5M13.5 8H15M3 3l1 1M12 12l1 1M3 13l1-1M12 4l1-1" /></>}
      </svg>
    </button>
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
        <ThemeToggle />
      </div>
    </header>
  );
}
