/** Pairing without typing: the same internet connection, and a press on the dial. */
import { env, runInDurableObject } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import { FACES } from "../src/lobby";
import type { Data } from "../src/util";
import { BOSS, families, Person, until, wait, Yamper } from "./tools";

const look = async (person: Person, from: string) =>
  (await person.ask("pair/near", {}, { "CF-Connecting-IP": from })).data.found;
const yampers = async (person: Person) => ((await person.look()).heard[0]?.yampers as Data[]).map((y) => y.id);

describe("pairing with the dial", () => {
  it("works on the same connection, and tells the page", async () => {
    const boss = await new Person(BOSS).login();
    const page = await boss.look();
    const yamper = new Yamper();
    const lobby = await yamper.wait("192.0.2.10");
    expect(await look(boss, "192.0.2.10")).toBe("ask");
    const { k, seconds } = await lobby.find({ t: "ask" });
    expect(seconds).toBe(12);
    expect(await look(boss, "192.0.2.10")).toBe("ask");
    await until(() => lobby.heard.filter((m) => m.t === "ask").length === 2);
    expect(lobby.heard.filter((m) => m.t === "ask").every((m) => m.k === k)).toBe(true);
    lobby.tell({ t: "press", k });
    const { face } = await lobby.find({ t: "show", k });
    expect(FACES).toContain(face);
    expect(lobby.heard.some((m) => m.t === "paired")).toBe(false); // a press alone is not enough
    expect(await look(boss, "192.0.2.10")).toBe("pick");
    expect(await boss.ask("pair/face", { face })).toEqual({ status: 200, data: { id: yamper.id } });
    await lobby.find({ t: "paired" });
    await page.find({ t: "new", id: yamper.id });
    expect(await look(boss, "192.0.2.10")).toBe("none");
  });

  it("needs the press, the right question, and a question that is still open", async () => {
    const boss = await new Person(BOSS).login();
    const lobby = await new Yamper().wait("192.0.2.11");
    lobby.tell({ t: "press" });
    lobby.tell({ t: "press", k: "" });
    lobby.ws.send("nonsense");
    lobby.ws.send("null");
    await look(boss, "192.0.2.11");
    const { k } = await lobby.find({ t: "ask" });
    lobby.tell({ t: "press", k: "ANOTHERONE22" });
    await wait(50);
    await runInDurableObject(env.LOBBY.getByName("lobby"), async (_, state) => {
      for (const socket of state.getWebSockets()) {
        const guest = socket.deserializeAttachment() as { ask?: object };
        if (guest.ask) socket.serializeAttachment({ ...guest, ask: { ...guest.ask, until: Date.now() - 1 } });
      }
    });
    lobby.tell({ t: "press", k });
    await wait(50);
    expect(lobby.heard.some((m) => m.t === "show")).toBe(false);
    expect((await boss.ask("pair/face", { face: "love" })).status).toBe(404);
    expect(await yampers(boss)).toEqual([]);
  });

  it("refuses something that only pretends to be this Yamper", async () => {
    const boss = await new Person(BOSS).login();
    const fake = await new Yamper().wait("192.0.2.16");
    await look(boss, "192.0.2.16");
    fake.tell({ t: "press", k: (await fake.find({ t: "ask" })).k });
    const { face } = await fake.find({ t: "show" });
    // The real eyes show something else. After one wrong answer the right one does not count either.
    for (const seen of ["none", face]) expect((await boss.ask("pair/face", { face: seen })).status).toBe(404);
    await fake.find({ t: "hide" });
    expect(await look(boss, "192.0.2.16")).toBe("none");
    expect(await yampers(boss)).toEqual([]);
  });

  it("does not find a Yamper somewhere else, or an older one", async () => {
    const boss = await new Person(BOSS).login();
    await new Yamper().wait("192.0.2.12");
    await new Yamper().open();
    expect(await look(boss, "192.0.2.13")).toBe("none");
    expect(await look(boss, "127.0.0.1")).toBe("none");
  });

  it("leaves it to the code when there are more", async () => {
    const boss = await new Person(BOSS).login();
    const [one, two] = [await new Yamper().wait("192.0.2.14"), await new Yamper().wait("192.0.2.14")];
    expect(await look(boss, "192.0.2.14")).toBe("many");
    expect([...one.heard, ...two.heard].some((m) => m.t === "ask")).toBe(false);
  });

  it("knows a home by the first half of a long address", async () => {
    const boss = await new Person(BOSS).login();
    await new Yamper().wait("2001:db8:0:7:1:2:3:4");
    expect(await look(boss, "2001:0db8::0007:aaaa:0:0:9")).toBe("ask");
    expect(await look(boss, "2001:db8:0:8:1:2:3:4")).toBe("none");
  });

  it("only lets the household answer that asked", async () => {
    const { boss, noor } = await families();
    const yamper = new Yamper();
    const lobby = await yamper.wait("192.0.2.15");
    const stranger = await new Person("stranger@example.com").ask("pair/near", {}, { "CF-Connecting-IP": "192.0.2.15" });
    expect(stranger.status).toBe(401);
    expect(await look(noor, "192.0.2.15")).toBe("ask");
    lobby.tell({ t: "press", k: (await lobby.find({ t: "ask" })).k });
    const { face } = await lobby.find({ t: "show" });
    expect((await boss.ask("pair/face", { face })).status).toBe(404);
    expect((await noor.ask("pair/face", { face })).status).toBe(200);
    expect(await yampers(noor)).toEqual([yamper.id]);
    expect(await yampers(boss)).toEqual([]);
  });

  it("leaves it to the code when two households ask", async () => {
    const { boss, noor } = await families();
    const lobby = await new Yamper().wait("192.0.2.17");
    const { code } = await lobby.find({ t: "code" });
    expect(await look(noor, "192.0.2.17")).toBe("ask");
    expect(await look(boss, "192.0.2.17")).toBe("none");
    await lobby.find({ t: "hide" });
    expect(await look(noor, "192.0.2.17")).toBe("none");
    expect((await noor.ask("pair", { code })).status).toBe(200);
  });
});
