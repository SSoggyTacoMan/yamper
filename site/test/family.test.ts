import { env } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import type { Data } from "../src/util";
import { BOSS, families, Person, wait, Yamper } from "./tools";

const page = async (person: Person) => (await person.ask("household")).data as Data & { people: Data[]; invitations: { id: string }[] };
const change = (person: Person, data: Data) => person.ask("household", data);
const names = async (person: Person) => (await page(person)).people.map((p) => p.email);

/** Noor asks Sem, who already has an account. */
async function asked() {
  const all = await families();
  const sem = await new Person("sem@example.com").login();
  expect((await change(all.noor, { do: "invite", email: " SEM@example.com " })).status).toBe(200);
  return { ...all, sem };
}

describe("a household", () => {
  it("only moves someone who says yes, and shows them who asks", async () => {
    const { noor, sem, nextDoor } = await asked();
    const looking = await sem.look();
    expect(await names(noor)).toEqual([noor.email]);
    const wanted = [{ id: nextDoor.id, name: "Next door", from: noor.email }];
    expect((await sem.ask("me")).data.invitations).toEqual(wanted);
    expect((await change(sem, { do: "join", household: nextDoor.id })).status).toBe(200);
    expect(await names(noor)).toEqual([noor.email, sem.email]);
    expect(await page(sem)).toMatchObject({ owner: false, invited: [], invitations: [] });
    await wait(50);
    expect(looking.closed).toBe(4003);
    // The empty household they came from is gone.
    expect(await env.DB.prepare("SELECT COUNT(*) AS n FROM households").first("n")).toBe(2);
  });

  it("waits for someone without an account", async () => {
    const { noor } = await families();
    await change(noor, { do: "invite", email: "late@example.com" });
    const late = await new Person("late@example.com").login();
    expect((await page(late)).invitations).toHaveLength(1);
  });

  it("cannot be joined without an invitation, or after it was taken back or refused", async () => {
    const { noor, sem, nextDoor, home } = await asked();
    expect((await change(sem, { do: "join", household: home.id })).status).toBe(404);
    expect((await change(sem, { do: "join", household: "nothing" })).status).toBe(404);
    await change(noor, { do: "uninvite", email: sem.email });
    expect((await change(sem, { do: "join", household: nextDoor.id })).status).toBe(404);
    await change(noor, { do: "invite", email: sem.email });
    await change(sem, { do: "decline", household: nextDoor.id });
    expect((await change(sem, { do: "join", household: nextDoor.id })).status).toBe(404);
    expect((await page(noor)).invited).toEqual([]);
  });

  it("is not left behind with Yampers and nobody", async () => {
    const { sem, nextDoor } = await asked();
    await new Yamper().join(sem);
    expect((await change(sem, { do: "join", household: nextDoor.id })).status).toBe(409);
    expect((await sem.look()).heard[0]?.yampers).toHaveLength(1);
  });

  it("is managed by its owner only", async () => {
    const { boss, noor, sem, nextDoor } = await asked();
    await change(sem, { do: "join", household: nextDoor.id });
    for (const data of [
      { do: "rename", name: "Mine" },
      { do: "invite", email: "friend@example.com" },
      { do: "uninvite", email: "friend@example.com" },
      { do: "remove", email: noor.email },
    ]) {
      expect((await change(sem, data)).status).toBe(403);
    }
    expect((await change(noor, { do: "rename", name: "The attic" })).status).toBe(200);
    expect((await page(sem)).name).toBe("The attic");
    expect((await change(noor, { do: "remove", email: noor.email })).status).toBe(409);
    expect((await change(noor, { do: "remove", email: BOSS })).status).toBe(404);
    expect(await names(boss)).toEqual([BOSS]);
  });

  it("removes someone at once, who keeps an account but sees nothing of it", async () => {
    const { noor, sem, nextDoor } = await asked();
    await new Yamper().join(noor);
    await change(sem, { do: "join", household: nextDoor.id });
    const looking = await sem.look();
    expect(looking.heard[0]?.yampers).toHaveLength(1);
    expect((await change(noor, { do: "remove", email: sem.email })).status).toBe(200);
    await wait(50);
    expect(looking.closed).toBe(4003);
    expect((await sem.look()).heard[0]?.yampers).toEqual([]);
    expect(await page(sem)).toMatchObject({ owner: true, people: [{ email: sem.email }] });
  });

  it("goes to the next person when the owner leaves, but not when nobody is left", async () => {
    const { noor, sem, nextDoor } = await asked();
    expect((await change(noor, { do: "leave" })).status).toBe(409);
    await change(sem, { do: "join", household: nextDoor.id });
    expect((await change(noor, { do: "leave" })).status).toBe(200);
    expect(await page(sem)).toMatchObject({ name: "Next door", owner: true, people: [{ email: sem.email }] });
    expect((await page(noor)).owner).toBe(true);
  });

  it("someone who is moved by the admin does not become the owner", async () => {
    const { boss, noor, home } = await families();
    await new Person("old@example.com").login();
    await boss.ask("admin", { do: "let_in", email: noor.email, household: home.id });
    await boss.ask("admin", { do: "let_in", email: BOSS, household: home.id });
    expect(await page(boss)).toMatchObject({ owner: true, people: [{ email: BOSS }, { email: noor.email }] });
  });

  it("has a limit for invitations and for Yampers", async () => {
    const { noor, nextDoor } = await families();
    for (let i = 0; i < 20; i++) expect((await change(noor, { do: "invite", email: `n${i}@example.com` })).status).toBe(200);
    expect((await change(noor, { do: "invite", email: "more@example.com" })).status).toBe(429);
    for (let i = 0; i < 10; i++) {
      await env.DB.prepare("INSERT INTO yampers VALUES (?, 'x', ?, 1)").bind(`y${i}`, nextDoor.id).run();
    }
    const socket = await new Yamper().open();
    const { code } = await socket.find({ t: "code" });
    expect((await noor.ask("pair", { code })).status).toBe(409);
  });
});

describe("without a Yamper", () => {
  it("there are no apps", async () => {
    const { noor } = await families();
    expect((await noor.ask("apps/connect", { app: "todoist" })).status).toBe(409);
    expect((await noor.ask("apps/check", {})).status).toBe(409);
  });

  it("one connection cannot fill the place where new ones wait", async () => {
    const first = new Yamper();
    const waiting = [await first.wait("2001:db8:1:2::9")];
    for (let i = 0; i < 9; i++) waiting.push(await new Yamper().wait(`2001:db8:1:2::${i}`));
    await expect(new Yamper().wait("2001:db8:1:2::77")).rejects.toThrow("503");
    await first.wait("2001:db8:1:2::9"); // connecting again is not one more
    await new Yamper().wait("198.51.100.7");
    expect(waiting.filter((socket) => socket.closed)).toHaveLength(1);
  });

  it("another account does not give more guesses", async () => {
    const { noor } = await families();
    await env.DB.prepare("INSERT INTO limits (key, count, until) VALUES ('pair-from:local', 30, 9e15)").run();
    expect((await noor.ask("pair", { code: "AAAA" })).status).toBe(429);
  });
});
