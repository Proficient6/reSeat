import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

export default defineConfig({
  server: {
    fs: { allow: [fileURLToPath(new URL(".", import.meta.url)), fileURLToPath(new URL("../schemas/examples", import.meta.url))] },
    proxy: {
      "/mock-api": {
        target: "http://127.0.0.1:8787",
        rewrite: path => path.replace(/^\/mock-api/, ""),
      },
    },
  },
});
