import { useEffect, useState } from "react";
import Nav from "./sections/Nav.jsx";
import Hero, { HeroTry } from "./sections/Hero.jsx";
import Acts from "./sections/Acts.jsx";
import Knows from "./sections/Knows.jsx";
import Demo from "./sections/Demo.jsx";
import Ask from "./sections/Ask.jsx";
import Frontier, { NeoStrip } from "./sections/Frontier.jsx";
import Domains from "./sections/Domains.jsx";
import HowItWorks from "./sections/HowItWorks.jsx";
import Relate from "./sections/Relate.jsx";
import SkillLoop from "./sections/SkillLoop.jsx";
import SelfCorrect from "./sections/SelfCorrect.jsx";
import Trust from "./sections/Trust.jsx";
import Footer from "./sections/Footer.jsx";

// the page opens on four things a judge reads in a few minutes: what it is (hero), why it acts (the logged pair and the
// A/B), watch it (Graph Mug), what Neo4j Relate keeps; everything else (the tool graph to try, Codex results, what it
// knows, how it works, skills, every kind of work, a tool that changes, who wrote the edges) is one click down, in
// #more, which opens by itself when a link points inside it
export const MORE = ["try", "measured", "frontier-client", "knows", "how-it-works", "skills", "domains", "keeps-itself-right", "trust"];

const inMore = () => { const id = decodeURIComponent(location.hash.slice(1)); return id === "more" || MORE.includes(id) ? id : null; };

function More() {
  // open from the first render when the link points inside (setting .open during the page load left it unpainted)
  const [open, setOpen] = useState(() => !!inMore());
  useEffect(() => {
    let stop = () => {};
    // any = the page load: a link from outside to any section (#ask, #relate, ...) lands there too; the browser's own
    // jump runs before the sections are drawn, so it stays at the top
    const go = (any) => {
      stop();  // a newer link wins: the hold of the last one ends here
      const hash = decodeURIComponent(location.hash.slice(1));
      const id = inMore() || (any === true && /^[\w-]+$/.test(hash) ? hash : null);
      if (!id) return;
      if (inMore()) setOpen(true);
      // some sections draw nothing until their data is in (Domains; the 1,003-tool store can take seconds cold): wait for
      // the element, then jump; scroll anchoring keeps it in place as the sections above grow
      // ponytail: polls every 250 ms for up to 20 s; a MutationObserver if that ever shows
      // the browser's own smooth scroll to the hash and images loading above both move the target after one jump:
      // keep it under the nav for 3 s after it appears, unless the reader scrolls first
      const html = document.documentElement;
      html.style.scrollBehavior = "auto";
      let n = 0, held = 0, t;
      const EV = ["wheel", "touchstart", "keydown", "pointerdown"];
      stop = () => { clearInterval(t); html.style.scrollBehavior = ""; for (const k of EV) removeEventListener(k, stop); stop = () => {}; };
      for (const k of EV) addEventListener(k, stop, { passive: true });
      t = setInterval(() => {
        const el = document.getElementById(id);
        if (!el) { if (++n > 80) stop(); return; }
        const top = el.getBoundingClientRect().top, want = parseFloat(getComputedStyle(el).scrollMarginTop) || 0;
        if (Math.abs(top - want) > 4) el.scrollIntoView({ behavior: "instant" });
        if (++held > 12) stop();
      }, 250);
    };
    // a link into the fold: no browser smooth scroll racing the jump, and the same link twice (the fold closed in
    // between) opens it again although the hash does not change
    const click = (e) => {
      const a = e.target.closest?.('a[href^="#"]'), id = a && decodeURIComponent(a.getAttribute("href").slice(1));
      if (!id || !(id === "more" || MORE.includes(id))) return;
      e.preventDefault();
      if (location.hash !== "#" + id) history.pushState(null, "", "#" + id);
      go();
    };
    go(true);
    addEventListener("hashchange", go);
    document.addEventListener("click", click);
    return () => { stop(); removeEventListener("hashchange", go); document.removeEventListener("click", click); };
  }, []);
  return (
    <details id="more" className="more" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="wrap">
        <span className="more-title">All results and details</span>
        <span className="more-list">Try the tool graph, Codex on Neo4j's own servers, what the agent knows at each
          call, how it works, the skills it writes, every kind of work, a tool that changes, who wrote each edge</span>
      </summary>
      <section id="try" className="section">
        <div className="wrap">
          <h2>Type a task, see the tools it needs in run order</h2>
          {/* mounted on open: its catalog answers can take seconds and app.py answers one request at a time */}
          {open && <HeroTry />}
        </div>
      </section>
      <div id="measured" />
      <Frontier />
      <Knows />
      <HowItWorks />
      <SkillLoop />
      <Domains />
      <SelfCorrect />
      <Trust />
    </details>
  );
}

export default function App() {
  return (
    <>
      <Nav />
      <main>
        <Hero />
        <Acts />
        <NeoStrip />
        <Demo />
        <Ask />
        <Relate />
        <More />
      </main>
      <Footer />
    </>
  );
}
