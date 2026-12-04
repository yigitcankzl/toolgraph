import { Glyph } from "./Nav.jsx";
import { page, RUN_LOCALLY, STATIC } from "../api.js";
import "./Footer.css";

const REPO = "https://github.com/yigitcankzl/toolgraph";
const LINKS = [
  ["GitHub", REPO],
  ["README", `${REPO}#readme`],
  ["RESULTS.md", `${REPO}/blob/main/RESULTS.md`],
  ["Explorer", page("/explorer")],
];

export default function Footer() {
  return (
    <footer className="footer">
      <div className="wrap footer-inner">
        <div>
          <p className="footer-name"><Glyph /> Toolgraph</p>
          <p>Open source. Built on Neo4j Relate, an embedded graph database, and served to agents over MCP.</p>
          {STATIC && (
            <p className="footer-static">This is the static build: finding steps and the explorer run on Relate WebAssembly in
              this tab, without an API key (word search); the runs and the demos are recorded. Run it locally for the live
              demos: <code>{RUN_LOCALLY}</code>.</p>
          )}
        </div>
        <ul>
          {LINKS.map(([label, href]) => <li key={label}><a href={href}>{label}</a></li>)}
        </ul>
      </div>
    </footer>
  );
}
