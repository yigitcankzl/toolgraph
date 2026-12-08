import { useEffect, useState } from "react";
import Nav from "./sections/Nav.jsx";
import Hero, { HeroTry } from "./sections/Hero.jsx";
import Acts from "./sections/Acts.jsx";
import Knows from "./sections/Knows.jsx";
import Demo from "./sections/Demo.jsx";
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
    const go = () => {
      const id = inMore();
      if (!id) return;
      setOpen(true);
      // some sections draw nothing until their data is in (Domains; the 1,003-tool store can take seconds cold): wait for
      // the element, then jump; scroll anchoring keeps it in place as the sections above grow
      // ponytail: polls every 250 ms for up to 20 s; a MutationObserver if that ever shows
      let n = 0;
      const t = setInterval(() => {
        const el = document.getElementById(id);
        if (el || ++n > 80) clearInterval(t);
        el?.scrollIntoView({ behavior: "instant" });
      }, 250);
    };
    // the same link twice (the fold closed in between) changes no hash: open it on the click as well
    const click = (e) => {
      const a = e.target.closest?.('a[href^="#"]');
      if (a && a.getAttribute("href") === location.hash) setTimeout(go, 0);
    };
    go();
    addEventListener("hashchange", go);
    document.addEventListener("click", click);
    return () => { removeEventListener("hashchange", go); document.removeEventListener("click", click); };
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
        <Relate />
        <More />
      </main>
      <Footer />
    </>
  );
}
