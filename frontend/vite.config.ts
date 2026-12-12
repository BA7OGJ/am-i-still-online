import preact from "@preact/preset-vite";
import { defineConfig } from "vitest/config";

// 开发时把 /api 代理到本地后端；生产由 OpenResty 反代（阶段 5）。
export default defineConfig({
  plugins: [preact()],
  build: {
    target: "es2022",
    sourcemap: false,
    // 两个独立入口：公开页 index.html、管理台 admin.html。
    // 它们各自打包、各自加载，互不依赖（只有设计令牌共享）。
    rollupOptions: {
      input: {
        main: "index.html",
        admin: "admin.html",
      },
    },
  },
  server: {
    port: 5173,
    // 编辑器/工具可能用「同目录临时文件 + 重命名」的方式写盘，Vite 的 watcher
    // 去 watch 这些临时目录时会 EBUSY 崩掉，这里直接忽略它们。
    watch: {
      ignored: ["**/*.tmpdir/**", "**/.*.tmpdir/**", "**/.*.tmp"],
    },
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    include: ["tests/**/*.test.{ts,tsx}"],
    css: false,
    restoreMocks: true,
  },
});
