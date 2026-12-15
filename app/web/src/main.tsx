import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";

// Installable, and opens without the server (public/sw.js). Browsers allow it on https and localhost only.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(e => console.warn("No offline copy:", e));
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
