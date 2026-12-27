import { env, runDurableObjectAlarm, runInDurableObject } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import type { Data } from "../src/util";
import { BOSS, families, Person, until, wait, Yamper } from "./tools";

const last = (list: Data[], test: (m: Data) => unknown) => [...list].reverse().find(test);

describe("pairing", () => {
  it("works once, and then the code is worth nothing", async () => {
    const { boss, noor } = await families();
    const yamper = new Yamper();
    const lobby = await yamper.open();
    const { code, seconds } = await lobby.find({ t: "code" });
    expect(code).toMatch(/^[A-HJ-NP-Z2-9]{4}$/);
    expect(seconds).toBe(600);
    expect((await boss.ask("pair", { code: String(code).toLowerCase() })).status).toBe(200);
    expect((await noor.ask("pair", { code })).status).toBe(404);
  });

  it("expires", async () => {
    const boss = await new Person(BOSS).login();
    const lobby = await new Yamper().open();
    const { code } = await lobby.find({ t: "code" });
    const stub = env.LOBBY.getByName("lobby");
    await runInDurableObject(stub, async (_, state) => {
      for (const socket of state.getWebSockets()) {
        socket.serializeAttachment({ ...(socket.deserializeAttachment() as object), until: Date.now() - 1 });
      }
    });
    expect((await boss.ask("pair", { code })).status).toBe(404);
    await runDurableObjectAlarm(stub);
    await until(() => lobby.closed, "the lobby to close");
  });

  it("stops someone who keeps guessing, and changes the codes", async () => {
    const { boss, noor } = await families();
    const lobby = await new Yamper().open();
    const { code } = await lobby.find({ t: "code" });
    const wrong = code === "AAAA" ? "BBBB" : "AAAA";
    for (const person of [boss, noor]) {
      for (let i = 0; i < 10; i++) expect((await person.ask("pair", { code: wrong })).status).toBe(404);
      expect((await person.ask("pair", { code })).status).toBe(429);
    }
    const codes = lobby.heard.filter((m) => m.t === "code").map((m) => m.code);
    expect(codes).toHaveLength(2);
    expect(codes[1]).not.toBe(code);
  });

  it("cannot take a Yamper that has a home", async () => {
    const { boss, noor } = await families();
    const yamper = new Yamper();
    await yamper.join(noor);
    expect((await yamper.call("x".repeat(43))).status).toBe(401); // the right name, another secret
    const again = await yamper.open();
    await again.find({ t: "apps" });
    expect(again.heard.some((m) => m.t === "code")).toBe(false);
    expect((await boss.look()).heard[0]?.yampers).toEqual([]);
  });
});

describe("changes", () => {
  it("wait for Yamper, on every device at once", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const [phone, mac] = [await boss.look(), await boss.look()];
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    phone.tell({ t: "set", id, s: { volume: 35 } });
    const waiting = await mac.find((m) => (m.w as Data)?.volume);
    const asked = await yamper.find({ t: "set" });
    expect(asked.s).toEqual(waiting.w);
    const [n] = (asked.s as Record<string, [number, number]>).volume!;
    yamper.tell({ t: "now", s: { volume: 35 }, a: [{ n }] });
    for (const device of [phone, mac]) {
      const done = await device.find((m) => (m.s as Data)?.volume === 35);
      expect(done.w).toEqual({});
    }
  });

  it("only the newest answer ends the waiting", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const phone = await boss.look();
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    phone.tell({ t: "set", id, s: { volume: 20 } });
    phone.tell({ t: "set", id, s: { volume: 60 } });
    await until(() => yamper.heard.filter((m) => m.t === "set").length === 2);
    const [first, second] = yamper.heard.filter((m) => m.t === "set").map((m) => (m.s as Record<string, [number]>).volume![0]);
    yamper.tell({ t: "now", s: { volume: 20 }, a: [{ n: first }] });
    await phone.find((m) => (m.s as Data)?.volume === 20);
    expect((await boss.look()).heard[0]?.yampers).toMatchObject([{ w: { volume: [second, 60] } }]);
  });

  it("a refused change is not kept, and says why", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const phone = await boss.look();
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    phone.tell({ t: "set", id, s: { timezone: "Mars/Base" } });
    const [n] = ((await yamper.find({ t: "set" })).s as Record<string, [number]>).timezone!;
    yamper.tell({ t: "now", a: [{ n, no: "Unknown timezone" }] });
    expect(await phone.find((m) => m.no)).toMatchObject({ no: "Unknown timezone", w: {} });
  });

  it("are delivered when Yamper comes back, and only the last value", async () => {
    const boss = await new Person(BOSS).login();
    const robot = new Yamper();
    const first = await robot.join(boss);
    first.tell({ t: "now", s: { volume: 50, robot_name: "Pip" } });
    await wait(30);
    first.ws.close(1000);
    const phone = await boss.look();
    const offline = await until(() => (phone.heard[0]?.yampers as Data[])[0]);
    expect(offline).toMatchObject({ online: false, s: { volume: 50, robot_name: "Pip" } });
    expect(Math.abs(Number(offline.seen) - Date.now())).toBeLessThan(5000);
    for (const volume of [10, 20, 30]) phone.tell({ t: "set", id: robot.id, s: { volume } });
    phone.tell({ t: "do", id: robot.id, do: "find", ref: 1 });
    expect((await phone.find({ t: "done" })).no).toContain("offline");
    const second = await robot.open();
    const { s } = await second.find({ t: "set" });
    expect((s as Record<string, [number, number]>).volume![1]).toBe(30);
    expect(second.heard.some((m) => m.t === "do")).toBe(false);
  });

  it("strange values and strange settings go nowhere", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const phone = await boss.look();
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    phone.tell({ t: "set", id, s: { volume: 900, case_color: "red;x", owner_name: "Eve", battery: 3, ai: true, brain: "gpt" } });
    phone.tell({ t: "do", id, do: "explode", ref: 1 });
    phone.tell({ t: "do", id, do: "say", x: "<b>", ref: 2 });
    phone.ws.send("not json");
    await phone.find({ ref: 2 });
    expect(yamper.heard.filter((m) => m.t === "set" || m.t === "do")).toEqual([]);
    yamper.tell({ t: "now", s: { volume: "loud", robot_name: "x".repeat(500), secret: "x", battery: 50, models: [["a", { b: 1 }]], gpt: "yes" } });
    const news = await phone.find((m) => m.s);
    expect(news.s).toEqual({ battery: 50 });
  });
});

describe("live details", () => {
  it("are only asked for while someone looks", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    await wait(30);
    expect(yamper.heard.some((m) => m.t === "watch")).toBe(false);
    const [phone, mac] = [await boss.look(), await boss.look()];
    await until(() => yamper.heard.filter((m) => m.t === "watch" && m.on).length === 2);
    phone.ws.close(1000);
    await wait(50);
    expect(yamper.heard.some((m) => m.t === "watch" && !m.on)).toBe(false);
    mac.ws.close(1000);
    await yamper.find((m) => m.t === "watch" && !m.on);
  });

  it("sealed keys go to one browser and sealed words are never stored", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const [phone, mac] = [await boss.look(), await boss.look()];
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    phone.tell({ t: "key", id, k: "phone-key" });
    const { c, k } = await yamper.find({ t: "key" });
    expect(k).toBe("phone-key");
    yamper.tell({ t: "key", c, k: "yamper-key", w: "locked" });
    expect(await phone.find({ t: "key" })).toEqual({ t: "key", id, k: "yamper-key", w: "locked" });
    yamper.tell({ t: "now", l: { eyes: ["speaking", "happy", {}], light: 0, words: "hello" }, p: "SEALEDWORDS" });
    expect(await mac.find((m) => m.p)).toMatchObject({ p: "SEALEDWORDS", l: { eyes: ["speaking", "happy", {}], light: 0 } });
    expect(mac.heard.some((m) => m.t === "key" || (m.l as Data)?.words)).toBe(false);
    const { household } = (await env.DB.prepare("SELECT household FROM yampers").first<{ household: string }>())!;
    await runInDurableObject(env.HOUSEHOLD.getByName(household), async (_, state) => {
      const rows = ["yampers", "wants", "jobs", "apps"].map((t) => state.storage.sql.exec(`SELECT * FROM ${t}`).toArray());
      expect(JSON.stringify(rows)).not.toMatch(/SEALED|speaking|locked/);
    });
  });

  it("a Yamper that says nothing any more is offline", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const phone = await boss.look();
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    await yamper.find({ t: "watch" });
    const { household } = (await env.DB.prepare("SELECT household FROM yampers").first<{ household: string }>())!;
    const stub = env.HOUSEHOLD.getByName(household);
    await runInDurableObject(stub, async (_, state) => {
      const socket = state.getWebSockets("yamper")[0]!;
      const seen = Date.now() - 100_000;
      socket.serializeAttachment({ kind: "yamper", id, seen, asked: seen + 1000 });
    });
    await runDurableObjectAlarm(stub);
    expect(await phone.find({ online: false })).toMatchObject({ t: "y", id });
  });

  it("a page that vanished without a word does not keep Yamper talking", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const phone = await boss.look();
    const { household } = (await env.DB.prepare("SELECT household FROM yampers").first<{ household: string }>())!;
    const stub = env.HOUSEHOLD.getByName(household);
    await runDurableObjectAlarm(stub);
    expect(yamper.heard.some((m) => m.t === "watch" && !m.on)).toBe(false);
    await runInDurableObject(stub, async (_, state) => {
      const socket = state.getWebSockets("browser")[0]!;
      socket.serializeAttachment({ ...(socket.deserializeAttachment() as object), seen: Date.now() - 100_000 });
    });
    await runDurableObjectAlarm(stub);
    await yamper.find((m) => m.t === "watch" && !m.on);
    await until(() => phone.closed === 4002, "the silent page to be closed");
  });

  it("asks who sent what: a result goes to the one who asked", async () => {
    const boss = await new Person(BOSS).login();
    const yamper = await new Yamper().join(boss);
    const [phone, mac] = [await boss.look(), await boss.look()];
    const { id } = (phone.heard[0]?.yampers as Data[])[0]!;
    phone.tell({ t: "do", id, do: "login", back: "http://localhost/back/ai", ref: 7 });
    const { n } = await yamper.find({ t: "do" });
    yamper.tell({ t: "now", a: [{ n, r: { url: "https://openrouter.ai/auth" } }] });
    expect(await phone.find({ t: "done" })).toMatchObject({ ref: 7, r: { url: "https://openrouter.ai/auth" } });
    await wait(30);
    expect(mac.heard.some((m) => m.t === "done")).toBe(false);
  });

  it("a browser that floods is closed", async () => {
    const boss = await new Person(BOSS).login();
    await new Yamper().join(boss);
    const phone = await boss.look();
    for (let i = 0; i < 100; i++) phone.tell({ t: "nothing" });
    await until(() => phone.closed === 4008, "the flood to stop");
  });
});

describe("households", () => {
  it("cannot reach each other, also not by guessing", async () => {
    const { boss, noor } = await families();
    const mine = new Yamper();
    const hers = new Yamper();
    const [a, b] = [await mine.join(boss), await hers.join(noor)];
    const [bossLooks, noorLooks] = [await boss.look(), await noor.look()];
    expect((bossLooks.heard[0]?.yampers as Data[]).map((y) => y.id)).toEqual([mine.id]);
    expect((noorLooks.heard[0]?.yampers as Data[]).map((y) => y.id)).toEqual([hers.id]);
    a.heard.length = b.heard.length = 0;
    bossLooks.tell({ t: "set", id: hers.id, s: { volume: 1 } });
    bossLooks.tell({ t: "do", id: hers.id, do: "wipe", ref: 1 });
    bossLooks.tell({ t: "key", id: hers.id, k: "x" });
    noorLooks.tell({ t: "set", id: mine.id, s: { volume: 1 } });
    b.tell({ t: "now", s: { robot_name: "Hers" } });
    await noorLooks.find((m) => (m.s as Data)?.robot_name === "Hers");
    await wait(50);
    expect(a.heard).toEqual([]);
    expect(b.heard).toEqual([]);
    expect(JSON.stringify(bossLooks.heard)).not.toContain("Hers");
    expect(JSON.stringify(bossLooks.heard)).not.toContain(hers.id);
  });
});

describe("giving away", () => {
  it("wipes, and only then can someone else have it", async () => {
    const { boss, noor } = await families();
    const robot = new Yamper();
    const old = await robot.join(boss);
    const phone = await boss.look();
    phone.tell({ t: "do", id: robot.id, do: "wipe", ref: 1 });
    const { n } = await old.find({ do: "wipe" });
    await phone.find({ leaving: true });
    expect((await robot.call()).status).toBe(101); // still at home until it is really wiped
    const home = await robot.open();
    expect(await home.find({ do: "wipe" })).toMatchObject({ n });
    home.tell({ t: "now", a: [{ n }] });
    await home.find({ t: "gone" });
    await phone.find({ t: "left", id: robot.id });
    expect((await boss.look()).heard[0]?.yampers).toEqual([]);
    const fresh = new Yamper();
    await fresh.join(noor);
    expect((await noor.look()).heard[0]?.yampers).toHaveLength(1);
  });

  it("waits for a Yamper that is offline, and other changes stop", async () => {
    const boss = await new Person(BOSS).login();
    const robot = new Yamper();
    (await robot.join(boss)).ws.close(1000);
    await wait(30);
    const phone = await boss.look();
    phone.tell({ t: "set", id: robot.id, s: { volume: 5 } });
    phone.tell({ t: "do", id: robot.id, do: "wipe", ref: 1 });
    await phone.find({ leaving: true });
    const back = await robot.open();
    const { n } = await back.find({ do: "wipe" });
    expect(back.heard.some((m) => m.t === "set")).toBe(false);
    back.tell({ t: "now", a: [{ n }] });
    await back.find({ t: "gone" });
    expect(await env.DB.prepare("SELECT COUNT(*) AS n FROM yampers").first("n")).toBe(0);
  });
});
