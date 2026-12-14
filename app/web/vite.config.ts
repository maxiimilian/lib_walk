import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` serves the UI on :5173 and forwards the API to the app server (libwalk-server) on :8050.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8050" } },
});
