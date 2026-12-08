import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./generated/legacy.css";
import App from "./App";

// The core script (app2core.js: app.html's own script) looks every element up at load, so the chrome is in the DOM first.
const root = createRoot(document.getElementById("root")!);
flushSync(() => root.render(<App />));
const core = document.createElement("script");
core.src = "app2core.js";
document.body.appendChild(core);
