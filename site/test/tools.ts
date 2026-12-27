/** People with a browser, and Yampers, against the real server. */
import { exports } from "cloudflare:workers";
import { expect } from "vitest";
import type { Data } from "../src/util";

export const HERE = "http://localhost";
export const BOSS = "boss@example.com";
const worker = exports.default as unknown as Fetcher;

export const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

export async function until<T>(look: () => T | undefined | false | null, what = "something"): Promise<T> {
  for (let i = 0; i < 200; i++) {
    const found = look();
    if (found) return found;
    await wait(10);
  }
  throw new Error(`waited too long for ${what}`);
}

class Socket {
  heard: Data[] = [];
  closed = 0;
  constructor(readonly ws: WebSocket) {
    ws.accept();
    ws.addEventListener("message", ({ data }) => {
      if (data !== "o") this.heard.push(JSON.parse(String(data)) as Data);
    });
    ws.addEventListener("close", ({ code }) => {
      this.closed = code || 1;
    });
  }
  tell = (message: Data) => this.ws.send(JSON.stringify(message));
  find = (test: Data | ((m: Data) => unknown), what?: string) =>
    until(
      () => this.heard.find((m) => (typeof test === "function" ? test(m) : Object.entries(test).every(([k, v]) => m[k] === v))),
      what ?? JSON.stringify(test),
    );
}

export class Person {
  cookie = "";
  constructor(readonly email: string) {}

  async ask(path: string, data?: Data, headers: Record<string, string> = {}): Promise<{ status: number; data: Data }> {
    const answer = await worker.fetch(`${HERE}/api/${path}`, {
      method: data ? "POST" : "GET",
      headers: { Origin: HERE, Cookie: this.cookie, ...headers },
      body: data && JSON.stringify(data),
    });
    const cookie = answer.headers.get("Set-Cookie");
    if (cookie) this.cookie = cookie.split(";")[0] ?? "";
    return { status: answer.status, data: (await answer.json()) as Data };
  }

  async login(): Promise<this> {
    const { data } = await this.ask("login", { email: this.email });
    expect(data.code).toMatch(/^\d{6}$/);
    expect((await this.ask("login/check", { email: this.email, code: data.code })).status).toBe(200);
    return this;
  }

  async look(headers: Record<string, string> = {}): Promise<Socket> {
    const answer = await worker.fetch(`${HERE}/api/live`, {
      headers: { Upgrade: "websocket", Origin: HERE, Cookie: this.cookie, ...headers },
    });
    if (!answer.webSocket) throw new Error(`no socket: ${answer.status}`);
    const socket = new Socket(answer.webSocket);
    await socket.find({ t: "all" });
    return socket;
  }
}

const hex = (n: number) => [...crypto.getRandomValues(new Uint8Array(n))].map((b) => b.toString(16).padStart(2, "0")).join("");

export class Yamper {
  constructor(
    readonly id = hex(12),
    readonly secret = hex(21),
  ) {}

  async call(secret = this.secret, headers: Record<string, string> = {}): Promise<Response> {
    return worker.fetch(`${HERE}/api/device`, {
      headers: { Upgrade: "websocket", Authorization: `Yamper ${this.id}.${secret}`, ...headers },
    });
  }

  async open(): Promise<Socket> {
    const answer = await this.call();
    if (!answer.webSocket) throw new Error(`no socket: ${answer.status}`);
    return new Socket(answer.webSocket);
  }

  /** A new one that can ask for a press on its dial, on this internet connection. */
  async wait(from: string): Promise<Socket> {
    const answer = await this.call(this.secret, { "X-Yamper-Dial": "1", "CF-Connecting-IP": from });
    if (!answer.webSocket) throw new Error(`no socket: ${answer.status}`);
    return new Socket(answer.webSocket);
  }

  /** From a new Yamper to a member of the family. */
  async join(person: Person): Promise<Socket> {
    const lobby = await this.open();
    const { code } = await lobby.find({ t: "code" });
    const answer = await person.ask("pair", { code });
    expect(answer).toEqual({ status: 200, data: { id: this.id } });
    await lobby.find({ t: "paired" });
    const home = await this.open();
    await home.find({ t: "apps" });
    return home;
  }
}

/** The boss, and a family in a household of its own. */
export async function families() {
  const boss = await new Person(BOSS).login();
  await boss.ask("admin", { do: "house", name: "Next door" });
  const { data } = await boss.ask("admin");
  const houses = data.households as { id: string; name: string }[];
  const nextDoor = houses.find((house) => house.name === "Next door")!;
  await boss.ask("admin", { do: "let_in", email: "noor@example.com", household: nextDoor.id });
  const noor = await new Person("noor@example.com").login();
  return { boss, noor, home: houses.find((house) => house.name === "Home")!, nextDoor };
}
