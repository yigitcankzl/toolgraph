import Nav from "./sections/Nav.jsx";
import Hero from "./sections/Hero.jsx";
import Demo from "./sections/Demo.jsx";
import Frontier from "./sections/Frontier.jsx";
import Scoreboard from "./sections/Scoreboard.jsx";
import Numbers from "./sections/Numbers.jsx";
import Domains from "./sections/Domains.jsx";
import HowItWorks from "./sections/HowItWorks.jsx";
import Relate from "./sections/Relate.jsx";
import SkillLoop from "./sections/SkillLoop.jsx";
import SelfCorrect from "./sections/SelfCorrect.jsx";
import AgentGets from "./sections/AgentGets.jsx";
import Trust from "./sections/Trust.jsx";
import Footer from "./sections/Footer.jsx";

export default function App() {
  return (
    <>
      <Nav />
      <main>
        <Hero />
        <Demo />
        <Domains />
        <Frontier />
        <SkillLoop />
        <SelfCorrect />
        <HowItWorks />
        <Relate />
        <Trust />
        <AgentGets />
        <Scoreboard />
        <Numbers />
      </main>
      <Footer />
    </>
  );
}
