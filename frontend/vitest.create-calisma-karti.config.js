import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
import vue from "@vitejs/plugin-vue";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..");
const spaRoot = path.resolve(repoRoot, "erpnextkta/public/create-calisma-karti");

export default defineConfig({
  cacheDir: path.resolve(__dirname, "node_modules/.vite-create-calisma-karti"),
  plugins: [vue()],
  resolve: {
    dedupe: ["vue"],
    alias: {
      vue: path.resolve(__dirname, "node_modules/vue"),
      "@vue/test-utils": path.resolve(__dirname, "node_modules/@vue/test-utils"),
      vitest: path.resolve(__dirname, "node_modules/vitest"),
    },
  },
  server: {
    fs: {
      allow: [repoRoot],
    },
  },
  test: {
    root: spaRoot,
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.js"],
    fakeTimers: {
      enabled: true,
      shouldAdvanceTime: true,
    },
    // SFC <style scoped> bloklarını yoksay
    css: false,
  },
});
