import { cloudflareTest, readD1Migrations } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";

export default defineConfig(async () => ({
  plugins: [
    cloudflareTest({
      wrangler: { configPath: "./wrangler.jsonc" },
      miniflare: {
        bindings: {
          LOCAL: "yes",
          ADMIN_EMAIL: "Boss@Example.com",
          COMPOSIO_API_KEY: "composio-secret",
          TURNSTILE_SITEKEY: "site-key",
          TURNSTILE_SECRET: "turnstile-secret",
          COMPOSIO_AUTH: { googlecalendar: "ac_cal", todoist: "ac_todo", notion: "", slack: "", gmail: "ac_mail" },
          MIGRATIONS: await readD1Migrations("./migrations"),
        },
      },
    }),
  ],
  test: { include: ["test/**/*.test.ts"], setupFiles: ["./test/setup.ts"] },
}));
