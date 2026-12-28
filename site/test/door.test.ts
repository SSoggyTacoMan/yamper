import { env } from "cloudflare:test";
import { exports } from "cloudflare:workers";
import { describe, expect, it, vi } from "vitest";
import { BOSS, families, HERE, Person, wait, Yamper } from "./tools";

const everything = async () => {
  const tables = await env.DB.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE '\\_%' ESCAPE '\\'").all<{ name: string }>();
  const rows = await Promise.all(tables.results.map((t) => env.DB.prepare(`SELECT * FROM ${t.name}`).all()));
  return JSON.stringify(rows.map((row) => row.results));
};

describe("logging in", () => {
  it("gives everyone a household of their own, also when they click twice", async () => {
    const { boss } = await families();
    await new Yamper().join(boss);
    const stranger = new Person("stranger@example.com");
    const { code } = (await stranger.ask("login", { email: stranger.email })).data;
    expect((await stranger.ask("me")).status).toBe(401);
    expect((await stranger.ask("login/check", { email: stranger.email, code })).status).toBe(200);
    await new Person(stranger.email).login();
    expect((await stranger.look()).heard[0]?.yampers).toEqual([]);
    const { data } = await stranger.ask("household");
    expect(data).toMatchObject({ name: "Home", owner: true, people: [{ email: stranger.email, owner: true }] });
    expect(((await boss.ask("admin")).data.households as unknown[]).length).toBe(3);
  });

  it("keeps out who the admin removed, without a reason, until they are welcome again", async () => {
    const { boss, noor } = await families();
    await boss.ask("admin", { do: "remove", email: noor.email });
    expect(await noor.ask("login", { email: noor.email })).toEqual({ status: 200, data: { ok: true } });
    expect((await boss.ask("admin")).data.blocked).toEqual([noor.email]);
    await boss.ask("admin", { do: "unblock", email: noor.email });
    await noor.login();
    expect((await noor.ask("me")).status).toBe(200);
  });

  it("sends codes to a limited number of new addresses a day, and always to people it knows", async () => {
    const boss = await new Person(BOSS).login();
    await boss.ask("admin");
    await env.DB.prepare("INSERT INTO limits (key, count, until) VALUES ('mail-new', 70, 9e15)").run();
    expect((await new Person("new@example.com").ask("login", { email: "new@example.com" })).status).toBe(429);
    await boss.login();
  });

  it("uses a code once, and only the newest one", async () => {
    const boss = new Person(BOSS);
    const old = (await boss.ask("login", { email: BOSS })).data.code;
    const code = (await boss.ask("login", { email: ` ${BOSS.toUpperCase()} ` })).data.code;
    if (old !== code) expect((await boss.ask("login/check", { email: BOSS, code: old })).status).toBe(403);
    expect((await boss.ask("login/check", { email: BOSS, code })).status).toBe(200);
    expect((await new Person(BOSS).ask("login/check", { email: BOSS, code })).status).toBe(403);
    expect((await boss.ask("me")).data).toEqual({ email: BOSS, admin: true, local: true, invitations: [] });
  });

  it("stops after five wrong guesses, also at the same moment", async () => {
    const boss = new Person(BOSS);
    const { code } = (await boss.ask("login", { email: BOSS })).data;
    const wrong = code === "000000" ? "111111" : "000000";
    await Promise.all(Array.from({ length: 5 }, () => boss.ask("login/check", { email: BOSS, code: wrong })));
    expect((await boss.ask("login/check", { email: BOSS, code })).status).toBe(403);
  });

  it("forgets old codes and limits how many are sent", async () => {
    const boss = new Person(BOSS);
    const { code } = (await boss.ask("login", { email: BOSS })).data;
    await env.DB.prepare("UPDATE codes SET expires = 1").run();
    expect((await boss.ask("login/check", { email: BOSS, code })).status).toBe(403);
    for (let i = 0; i < 4; i++) await boss.ask("login", { email: BOSS });
    expect((await boss.ask("login", { email: BOSS })).status).toBe(429);
  });

  it("online, only sends a code to a person with a browser, and never shows it", async () => {
    const LIVE = "https://yamper.ssoggy.com";
    let verdict: unknown = { success: true, hostname: "yamper.ssoggy.com" };
    const asked: string[] = [];
    vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
      asked.push(String(init.body));
      if (verdict instanceof Error) throw verdict;
      return Response.json(verdict);
    });
    const send = async (proof?: unknown) => {
      const answer = await (exports.default as unknown as Fetcher).fetch(`${LIVE}/api/login`, {
        method: "POST",
        headers: { Origin: LIVE },
        body: JSON.stringify({ email: "nobody@example.com", proof }),
      });
      return { status: answer.status, data: await answer.json() };
    };
    try {
      expect(await send("good")).toEqual({ status: 200, data: { ok: true } });
      expect(JSON.parse(asked[0]!)).toEqual({ secret: "turnstile-secret", response: "good" });
      for (const proof of [undefined, "", 5, "x".repeat(3000)]) expect((await send(proof)).status).toBe(403);
      expect(asked).toHaveLength(1);
      for (const no of [{ success: false }, { success: true, hostname: "evil.example" }, {}, new Error("down")]) {
        verdict = no;
        expect((await send("bad")).status).toBe(403);
      }
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("keeps no code, session or secret that could be used", async () => {
    const boss = new Person(BOSS);
    const { code } = (await boss.ask("login", { email: BOSS })).data;
    expect(await everything()).not.toContain(String(code));
    await boss.ask("login/check", { email: BOSS, code });
    const yamper = new Yamper();
    await yamper.join(boss);
    const stored = await everything();
    expect(stored).toContain(yamper.id);
    expect(stored).not.toContain(yamper.secret);
    expect(stored).not.toContain(boss.cookie.split("=")[1]);
  });

  it("ends a session on logout", async () => {
    const boss = await new Person(BOSS).login();
    const copy = new Person(BOSS);
    copy.cookie = boss.cookie;
    await boss.ask("logout", {});
    expect((await copy.ask("me")).status).toBe(401);
  });

  it("does nothing for another website", async () => {
    const boss = await new Person(BOSS).login();
    for (const Origin of ["https://evil.example", "null", ""]) {
      expect((await boss.ask("pair", { code: "AAAA" }, { Origin })).status).toBe(403);
      await expect(boss.look({ Origin })).rejects.toThrow("403");
    }
  });
});

describe("the admin", () => {
  it("is the only one with an admin page", async () => {
    const { noor, nextDoor } = await families();
    expect((await noor.ask("admin")).status).toBe(404);
    for (const request of [
      { do: "let_in", email: "friend@example.com", household: nextDoor.id },
      { do: "house", name: "Mine" },
      { do: "remove", email: BOSS },
    ]) {
      expect((await noor.ask("admin", request)).status).toBe(404);
    }
    expect((await noor.ask("me")).data.admin).toBe(false);
  });

  it("sees people and a number, and nothing about a Yamper", async () => {
    const { boss, noor } = await families();
    const yamper = new Yamper();
    const socket = await yamper.join(noor);
    socket.tell({ t: "now", s: { robot_name: "Bliksem", volume: 40, wifi: "Noors WiFi" } });
    await wait(50);
    const { data } = await boss.ask("admin");
    expect(JSON.stringify(data)).not.toMatch(/Bliksem|WiFi|volume/);
    expect(JSON.stringify(data)).not.toContain(yamper.id);
    const house = (data.households as { name: string; yampers: number; people: string[] }[])[1]!;
    expect([house.name, house.yampers, house.people]).toEqual(["Next door", 1, ["noor@example.com"]]);
  });

  it("removes someone at once, on every device", async () => {
    const { boss, noor } = await families();
    const looking = await noor.look();
    await boss.ask("admin", { do: "remove", email: noor.email });
    expect((await noor.ask("me")).status).toBe(401);
    await wait(50);
    expect(looking.closed).toBe(4003);
  });

  it("moves someone, who then sees the other household only", async () => {
    const { boss, noor, home } = await families();
    await new Yamper().join(boss);
    const before = await noor.look();
    expect(before.heard[0]?.yampers).toEqual([]);
    await boss.ask("admin", { do: "let_in", email: noor.email, household: home.id });
    await wait(50);
    expect(before.closed).toBe(4003);
    expect((await noor.look()).heard[0]?.yampers).toHaveLength(1);
  });

  it("cannot remove itself or a household that is in use", async () => {
    const { boss, nextDoor, noor } = await families();
    expect((await boss.ask("admin", { do: "remove", email: BOSS })).status).toBe(409);
    expect((await boss.ask("admin", { do: "drop", household: nextDoor.id })).status).toBe(409);
    await boss.ask("admin", { do: "remove", email: noor.email });
    expect((await boss.ask("admin", { do: "drop", household: nextDoor.id })).status).toBe(200);
    expect((await boss.ask("admin", { do: "let_in", email: "a@b.nl", household: nextDoor.id })).status).toBe(404);
  });
});

it("tells a visitor without a login nothing", async () => {
  for (const path of ["me", "admin", "household", "live", "apps/check", "nothing"]) {
    const answer = await (exports.default as unknown as Fetcher).fetch(`${HERE}/api/${path}`, { headers: { Origin: HERE } });
    expect(answer.status).toBe(401);
  }
});
