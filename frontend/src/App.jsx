import Nav from "./sections/Nav.jsx";
import Hero from "./sections/Hero.jsx";
import Acts from "./sections/Acts.jsx";
import Knows from "./sections/Knows.jsx";
import Demo from "./sections/Demo.jsx";
import Frontier from "./sections/Frontier.jsx";
import Domains from "./sections/Domains.jsx";
import HowItWorks from "./sections/HowItWorks.jsx";
import Relate from "./sections/Relate.jsx";
import SkillLoop from "./sections/SkillLoop.jsx";
import SelfCorrect from "./sections/SelfCorrect.jsx";
import Trust from "./sections/Trust.jsx";
import Footer from "./sections/Footer.jsx";

// the page reads as one story: memory that acts at the call (hero, install, the headline A/B), what the agent knows at
// every call (tools in order, what's there, what happened last time, what worked), watch it (Graph Mug), how it works,
// what worked (skills), what was measured, Relate under the hood, when a tool changes, who wrote the edges
export default function App() {
  return (
    <>
      <Nav />
      <main>
        <Hero />
        <Acts />
        <Knows />
        <Demo />
        <HowItWorks />
        <SkillLoop />
        <div id="measured" />
        <Frontier />
        <Domains />
        <Relate />
        <SelfCorrect />
        <Trust />
      </main>
      <Footer />
    </>
  );
}
