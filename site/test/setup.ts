import { applyD1Migrations, env, reset } from "cloudflare:test";
import { beforeEach } from "vitest";

/** Every test starts with an empty server. */
beforeEach(async () => {
  await reset();
  await applyD1Migrations(env.DB, (env as unknown as { MIGRATIONS: Parameters<typeof applyD1Migrations>[1] }).MIGRATIONS);
});
