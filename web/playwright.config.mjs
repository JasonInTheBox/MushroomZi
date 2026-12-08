import { defineConfig } from "@playwright/test";

const url = new URL("http://127.0.0.1:4173");

export default defineConfig({
    testDir: "./e2e",
    workers: 1,
    use: { baseURL: url.origin, browserName: "chromium" },
    webServer: {
        command: `python e2e/serve_export.py ${url.port}`,
        url: url.origin,
        timeout: 10_000,
    },
});
