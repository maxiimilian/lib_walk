import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
// @ts-expect-error: a plain ES module without types
import { generate, textSource } from "./scripts/text.mjs";

// The UI's texts: src/text.yaml -> src/text.gen.ts, again whenever the YAML changes.
function texts(): Plugin {
  return {
    name: "libwalk-texts",
    buildStart() { generate(); },
    configureServer(server) {
      server.watcher.add(textSource);
      server.watcher.on("change", f => { if (f === textSource) generate(); });
    },
  };
}

// `npm run dev` serves the UI on :5173 and forwards the API to the app server (libwalk-server) on :8050.
export default defineConfig({
  plugins: [texts(), react()],
  server: { proxy: { "/api": "http://localhost:8050" } },
});
