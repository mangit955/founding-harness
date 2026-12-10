import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the API runs on :8000 (uvicorn or compose); Vite forwards API calls to it.
// In production the API serves the built files itself, so there is no proxy and no CORS.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      "/public": "http://localhost:8000",
      "/healthz": "http://localhost:8000",
    },
  },
});
