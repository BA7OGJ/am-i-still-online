import { render } from "preact";

import { App } from "./App";
import "../styles/tokens.css";
import "./styles/admin.css";

const root = document.getElementById("admin");
if (root !== null) {
  render(<App />, root);
}
