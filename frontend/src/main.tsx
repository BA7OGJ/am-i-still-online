import { render } from "preact";

import { App } from "./App";
import "./styles/tokens.css";
import "./styles/global.css";

const root = document.getElementById("app");
if (root === null) {
  throw new Error("缺少 #app 挂载点");
}

render(<App />, root);
