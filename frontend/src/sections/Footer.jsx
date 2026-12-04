import { Glyph } from "./Nav.jsx";
import "./Footer.css";

const REPO = "https://github.com/yigitcankzl/toolgraph";
const LINKS = [
  ["GitHub", REPO],
  ["README", `${REPO}#readme`],
  ["RESULTS.md", `${REPO}/blob/main/RESULTS.md`],
  ["Explorer", "/explorer"],
];

export default function Footer() {
  return (
    <footer className="footer">
      <div className="wrap footer-inner">
        <div>
          <p className="footer-name"><Glyph /> Toolgraph</p>
          <p>Open source. Built on Neo4j Relate, an embedded graph database, and served to agents over MCP.</p>
        </div>
        <ul>
          {LINKS.map(([label, href]) => <li key={label}><a href={href}>{label}</a></li>)}
        </ul>
      </div>
    </footer>
  );
}
