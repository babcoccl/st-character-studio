import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", "STUDIO_");
  return {
    plugins: [react()],
    server: {
      fs: { allow: [".", "../packages/bond-engine"] },
      host: "127.0.0.1",
      port: 5173,
      strictPort: true,
      proxy: { "/api": "http://127.0.0.1:" + (env.STUDIO_PORT || 8787) },
    },
  };
});
