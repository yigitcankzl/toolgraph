import Nav from "./sections/Nav.jsx";
import Hero from "./sections/Hero.jsx";
import Problem from "./sections/Problem.jsx";
import Demo from "./sections/Demo.jsx";
import Frontier from "./sections/Frontier.jsx";
import Domains from "./sections/Domains.jsx";
import HowItWorks from "./sections/HowItWorks.jsx";
import Relate from "./sections/Relate.jsx";
import SkillLoop from "./sections/SkillLoop.jsx";
import SelfCorrect from "./sections/SelfCorrect.jsx";
import Trust from "./sections/Trust.jsx";
import Footer from "./sections/Footer.jsx";

// the page reads as one explainer: what it is and how to install it, the problem, watch it, how it works (and what
// Relate stores), what it learns, what was measured, Relate under the hood, who wrote the edges
export default function App() {
  return (
    <>
      <Nav />
      <main>
        <Hero />
        <Problem />
        <Demo />
        <HowItWorks />
        <SkillLoop />
        <SelfCorrect />
        <div id="measured" />
        <Frontier />
        <Domains />
        <Relate />
        <Trust />
      </main>
      <Footer />
    </>
  );
}
