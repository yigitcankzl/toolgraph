import Nav from "./sections/Nav.jsx";
import Hero from "./sections/Hero.jsx";
import Demo from "./sections/Demo.jsx";
import CallPath from "./sections/CallPath.jsx";
import Numbers from "./sections/Numbers.jsx";
import HowItWorks from "./sections/HowItWorks.jsx";
import AgentGets from "./sections/AgentGets.jsx";
import SelfCorrect from "./sections/SelfCorrect.jsx";
import Trust from "./sections/Trust.jsx";
import TryIt from "./sections/TryIt.jsx";
import Relate from "./sections/Relate.jsx";
import Footer from "./sections/Footer.jsx";

export default function App() {
  return (
    <>
      <Nav />
      <main>
        <Hero />
        <Demo />
        <CallPath />
        <Numbers />
        <HowItWorks />
        <AgentGets />
        <SelfCorrect />
        <Trust />
        <TryIt />
        <Relate />
      </main>
      <Footer />
    </>
  );
}
