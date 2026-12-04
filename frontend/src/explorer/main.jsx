import { createRoot } from "react-dom/client";
import "../styles.css";
import Explorer from "./Explorer.jsx";

// links to the old explorer's scenes: the ones that moved to the landing page go there; find and skills stay here
const q = new URLSearchParams(location.search);
const moved = { overview: "/", agents: "/#demo", runs: "/#demo", learn: "/#keeps-itself-right", drift: "/#keeps-itself-right" };
const scene = q.get("scene");
if (scene in moved) location.replace(moved[scene]);
else {
  if (scene === "skills" && !q.get("store")) { q.set("store", "skills"); }
  createRoot(document.getElementById("root")).render(<Explorer params={q} />);
}
