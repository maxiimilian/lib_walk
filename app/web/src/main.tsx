import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { loadData } from "./api";
import { App } from "./App";
import { startRouter } from "./router";
import { init, useStore } from "./store";
import { loadLists, watchInbox } from "./zotero";
import "./styles.css";

// Installable, and opens without the server (public/sw.js). Browsers allow it on https and localhost only.
if (import.meta.env.PROD && "serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(e => console.warn("No offline copy:", e));
}

loadData().then(D => {
  init(D);
  startRouter();
  loadLists();
  watchInbox();
}).catch(e => useStore.setState({ error: String(e.message ?? e) }));

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
