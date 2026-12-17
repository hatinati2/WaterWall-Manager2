import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const developmentBase = "/manager2/";

export default defineConfig(({ command }) => ({
  // Production assets are relative so the installer-generated secret path can
  // be chosen at install time without rebuilding the frontend.
  base: command === "serve" ? developmentBase : "./",
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      [`${developmentBase}api`]: {
        target: "http://127.0.0.1:8000",
        changeOrigin: false,
      },
    },
  },
}));
