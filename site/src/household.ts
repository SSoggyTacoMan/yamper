/**
 * One household: its Yampers, and everyone who is looking at them.
 *
 * Every household is its own object with its own storage. Nothing in here can name another
 * household, so there is no question that could leak one.
 *
 * Yamper holds one connection, and this object sleeps while nothing happens. The heartbeat is
 * answered by the platform without waking it.
 */

import { DurableObject } from "cloudflare:workers";
import { type App, connectApp, disconnectApp, findAccounts, logins, runTool } from "./apps";
import { cleanAction, cleanLive, cleanSettings, cleanState } from "./protocol";
import { type Data, isData, now, parse, randomId, Refused } from "./util";

const SILENT = 75_000; // two missed heartbeats while someone looks
const FIRST_WORD = 10_000; // how long Yamper may take to say hello to a new visitor
const LOOK_AGAIN = 30_000;
const JOB_LIVES = 60_000;
const MESSAGES = 40; // from one browser in a second
const APP_CALLS = 30; // for one household in a minute

type Yamper = { kind: "yamper"; id: string; seen: number; asked: number };
type Browser = { kind: "browser"; id: string; email: string; seen: number };
type Attachment = Yamper | Browser;
type Row = Record<string, SqlStorageValue>;

const about = (socket: WebSocket) => socket.deserializeAttachment() as Attachment;
const open = (socket: WebSocket) => socket.readyState === WebSocket.OPEN;

export class Household extends DurableObject<Env> {
  private readonly sql = this.ctx.storage.sql;
  private readonly busy = new Map<string, { second: number; count: number }>();
  private calls = { minute: 0, count: 0 };

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    void ctx.blockConcurrencyWhile(async () => {
      this.sql.exec(`
        CREATE TABLE IF NOT EXISTS yampers (
          id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT '{}', seen INTEGER NOT NULL DEFAULT 0,
          leaving INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS wants (
          yamper TEXT NOT NULL, key TEXT NOT NULL, n INTEGER NOT NULL, value TEXT NOT NULL,
          PRIMARY KEY (yamper, key)
        );
        CREATE TABLE IF NOT EXISTS jobs (
          n INTEGER PRIMARY KEY, yamper TEXT NOT NULL, name TEXT NOT NULL, browser TEXT NOT NULL,
          ref INTEGER NOT NULL, made INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS apps (app TEXT PRIMARY KEY, account TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS counter (one INTEGER PRIMARY KEY CHECK (one = 1), n INTEGER NOT NULL);
        INSERT OR IGNORE INTO counter (one, n) VALUES (1, 0);
      `);
    });
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("p", "o"));
  }

  // --- Coming in. The worker has already checked who it is. ---

  override async fetch(request: Request): Promise<Response> {
    const yamper = request.headers.get("X-Yamper");
    const { 0: client, 1: server } = new WebSocketPair();
    if (yamper) this.yamperCame(server, yamper);
    else this.browserCame(server, request.headers.get("X-Email") ?? "");
    return new Response(null, { status: 101, webSocket: client });
  }

  private yamperCame(socket: WebSocket, id: string): void {
    for (const old of this.ctx.getWebSockets(`y:${id}`)) this.close(old, 4001, "a newer connection");
    this.ctx.acceptWebSocket(socket, ["yamper", `y:${id}`]);
    socket.serializeAttachment({ kind: "yamper", id, seen: now(), asked: 0 } satisfies Yamper);
    this.sql.exec("INSERT INTO yampers (id, seen) VALUES (?1, ?2) ON CONFLICT (id) DO UPDATE SET seen = ?2", id, now());
    this.send(socket, { t: "apps", on: this.apps() });
    // Whatever was asked while it was away.
    if (this.row(id)?.leaving) {
      const job = this.sql.exec("SELECT n FROM jobs WHERE yamper = ? AND name = 'wipe'", id).toArray()[0];
      this.send(socket, { t: "do", n: Number(job?.n ?? this.next()), do: "wipe" });
    } else {
      const wants = this.wants(id);
      if (Object.keys(wants).length) this.send(socket, { t: "set", s: wants });
    }
    if (this.browsers().length) this.look(socket);
    this.tell({ t: "y", id, online: true });
  }

  private browserCame(socket: WebSocket, email: string): void {
    const id = randomId(12);
    this.ctx.acceptWebSocket(socket, ["browser", `b:${id}`]);
    socket.serializeAttachment({ kind: "browser", id, email, seen: now() } satisfies Browser);
    this.send(socket, { t: "all", yampers: this.everything(), apps: this.apps(), offered: this.offered() });
    // Everyone gets the live details again; the new browser has none yet.
    for (const yamper of this.ctx.getWebSockets("yamper")) this.look(yamper);
    void this.ctx.storage.setAlarm(now() + FIRST_WORD + 500);
  }

  private look(socket: WebSocket): void {
    this.send(socket, { t: "watch", on: true });
    socket.serializeAttachment({ ...(about(socket) as Yamper), asked: now() });
  }

  // --- Small helpers ---

  private send(socket: WebSocket, message: Data): void {
    try {
      if (open(socket)) socket.send(JSON.stringify(message));
    } catch {
      // It is closing; the close event does the rest.
    }
  }

  private close(socket: WebSocket, code: number, reason: string): void {
    try {
      socket.close(code, reason);
    } catch {
      // Already closed.
    }
  }

  private browsers = () => this.ctx.getWebSockets("browser").filter(open);
  private yamper = (id: string) => this.ctx.getWebSockets(`y:${id}`).find(open);

  private tell(message: Data): void {
    for (const socket of this.browsers()) this.send(socket, message);
  }

  private next = () => Number(this.sql.exec("UPDATE counter SET n = n + 1 RETURNING n").one().n);
  private row = (id: string): Row | undefined => this.sql.exec("SELECT * FROM yampers WHERE id = ?", id).toArray()[0];
  private apps = () => this.sql.exec("SELECT app FROM apps").toArray().map((row) => String(row.app));
  private offered = () => Object.keys(logins(this.env));

  private wants(id: string): Record<string, [number, unknown]> {
    const rows = this.sql.exec("SELECT key, n, value FROM wants WHERE yamper = ?", id).toArray();
    return Object.fromEntries(rows.map((row) => [String(row.key), [Number(row.n), JSON.parse(String(row.value))]]));
  }

  private lastSign(socket: WebSocket): number {
    const heartbeat = this.ctx.getWebSocketAutoResponseTimestamp(socket)?.getTime() ?? 0;
    return Math.max(about(socket).seen, heartbeat);
  }

  private everything(): Data[] {
    return this.sql
      .exec("SELECT * FROM yampers ORDER BY rowid")
      .toArray()
      .map((row) => {
        const socket = this.yamper(String(row.id));
        return {
          id: row.id,
          s: JSON.parse(String(row.state)),
          w: this.wants(String(row.id)),
          online: !!socket,
          seen: socket ? this.lastSign(socket) : row.seen,
          leaving: !!row.leaving,
        };
      });
  }

  // --- Messages ---

  override async webSocketMessage(socket: WebSocket, raw: string | ArrayBuffer): Promise<void> {
    const from = about(socket);
    const message = parse(raw);
    if (!message) return;
    if (from.kind === "yamper") {
      socket.serializeAttachment({ ...from, seen: now() });
      await this.fromYamper(socket, from.id, message);
    } else if (this.tooMuch(from.id)) {
      this.close(socket, 4008, "too many messages");
    } else {
      this.fromBrowser(socket, from.id, message);
    }
  }

  private tooMuch(id: string): boolean {
    const second = Math.floor(now() / 1000);
    const last = this.busy.get(id);
    const count = last?.second === second ? last.count + 1 : 1;
    this.busy.set(id, { second, count });
    return count > MESSAGES;
  }

  private async fromYamper(socket: WebSocket, id: string, message: Data): Promise<void> {
    if (message.t === "now") {
      const news: Data = { t: "y", id };
      const state = cleanState(message.s);
      if (Object.keys(state).length) {
        const before = JSON.parse(String(this.row(id)?.state ?? "{}")) as Data;
        this.sql.exec("UPDATE yampers SET state = ? WHERE id = ?", JSON.stringify({ ...before, ...state }), id);
        news.s = state;
      }
      const live = cleanLive(message.l);
      if (live) news.l = live;
      if (typeof message.p === "string") news.p = message.p;
      const answers = (Array.isArray(message.a) ? message.a : []).filter(isData);
      const settled = answers.flatMap((answer) => this.settle(id, answer));
      if (settled.length) news.w = this.wants(id);
      const refused = settled.find((answer) => answer.no);
      if (refused) news.no = refused.no;
      if (Object.keys(news).length > 2) this.tell(news);
      if (answers.some((answer) => this.isWipe(id, answer))) await this.gone(id, socket);
    } else if (message.t === "key") {
      const browser = this.ctx.getWebSockets(`b:${String(message.c)}`)[0];
      if (browser) this.send(browser, { t: "key", id, k: message.k, w: message.w });
    } else if (message.t === "app") {
      this.send(socket, { t: "app", n: message.n, r: await this.useApp(id, message) });
    }
  }

  /** An answer to a setting ends the waiting; an answer to an action goes to who asked. */
  private settle(id: string, answer: Data): Data[] {
    const n = Number(answer.n);
    if (this.sql.exec("DELETE FROM wants WHERE yamper = ? AND n = ? RETURNING n", id, n).toArray().length) return [answer];
    // A newer value for the same setting has another number, so this one is simply old.
    const job = this.sql.exec("SELECT * FROM jobs WHERE yamper = ? AND n = ?", id, n).toArray()[0];
    if (!job || job.name === "wipe") return [];
    this.sql.exec("DELETE FROM jobs WHERE n = ?", n);
    const browser = this.ctx.getWebSockets(`b:${String(job.browser)}`)[0];
    if (browser) this.send(browser, { t: "done", ref: Number(job.ref), r: answer.r, no: answer.no });
    return [];
  }

  private isWipe(id: string, answer: Data): boolean {
    const rows = this.sql.exec("SELECT 1 FROM jobs WHERE yamper = ? AND n = ? AND name = 'wipe'", id, Number(answer.n));
    return rows.toArray().length > 0 && !answer.no;
  }

  /** Yamper has wiped itself. From now on it is a new one, for anyone. */
  private async gone(id: string, socket: WebSocket): Promise<void> {
    await this.env.DB.prepare("DELETE FROM yampers WHERE id = ?").bind(id).run();
    for (const table of ["wants", "jobs"]) this.sql.exec(`DELETE FROM ${table} WHERE yamper = ?`, id);
    this.sql.exec("DELETE FROM yampers WHERE id = ?", id);
    this.send(socket, { t: "gone" });
    this.close(socket, 1000, "goodbye");
    this.tell({ t: "left", id });
  }

  private fromBrowser(socket: WebSocket, browser: string, message: Data): void {
    const id = String(message.id);
    const row = this.row(id);
    if (!row) return;
    const yamper = this.yamper(id);
    if (message.t === "set" && !row.leaving) {
      const asked: Record<string, [number, unknown]> = {};
      for (const [key, value] of Object.entries(cleanSettings(message.s))) {
        const n = this.next();
        this.sql.exec(
          "INSERT OR REPLACE INTO wants (yamper, key, n, value) VALUES (?, ?, ?, ?)",
          ...[id, key, n, JSON.stringify(value)],
        );
        asked[key] = [n, value];
      }
      if (!Object.keys(asked).length) return;
      if (yamper) this.send(yamper, { t: "set", s: asked });
      this.tell({ t: "y", id, w: this.wants(id) });
    } else if (message.t === "key" && yamper) {
      this.send(yamper, { t: "key", c: browser, k: message.k });
    } else if (message.t === "do") {
      this.ask(socket, browser, id, yamper, message);
    }
  }

  private ask(socket: WebSocket, browser: string, id: string, yamper: WebSocket | undefined, message: Data): void {
    const action = cleanAction(message);
    const ref = Number(message.ref) || 0;
    const refuse = (no: string) => this.send(socket, { t: "done", ref, no });
    if (!action) return refuse("That did not work. Try again.");
    const wipe = action.do === "wipe";
    if (!yamper && !wipe) return refuse("It’s offline right now. Try again when it’s back.");
    this.sql.exec("DELETE FROM jobs WHERE made < ? AND name <> 'wipe'", now() - JOB_LIVES);
    if (wipe && this.row(id)?.leaving) return this.send(socket, { t: "done", ref });
    const n = this.next();
    this.sql.exec(
      "INSERT INTO jobs (n, yamper, name, browser, ref, made) VALUES (?, ?, ?, ?, ?, ?)",
      ...[n, id, String(action.do), browser, ref, now()],
    );
    if (wipe) {
      this.sql.exec("UPDATE yampers SET leaving = 1 WHERE id = ?", id);
      this.tell({ t: "y", id, leaving: true });
      this.send(socket, { t: "done", ref }); // it can take days; the page shows that it waits
    }
    if (yamper) this.send(yamper, { t: "do", n, ...action });
  }

  // --- Leaving, and noticing that someone left ---

  override async webSocketClose(socket: WebSocket, code: number, reason: string): Promise<void> {
    this.close(socket, code === 1005 || code === 1006 ? 1000 : code, reason);
    this.left(socket);
  }

  override async webSocketError(socket: WebSocket): Promise<void> {
    this.left(socket);
  }

  private left(socket: WebSocket): void {
    const who = about(socket);
    if (who.kind === "yamper") {
      if (this.yamper(who.id) || !this.row(who.id)) return; // it has a newer connection, or a new life
      const seen = this.lastSign(socket);
      this.sql.exec("UPDATE yampers SET seen = MAX(seen, ?) WHERE id = ?", seen, who.id);
      this.tell({ t: "y", id: who.id, online: false, seen });
    } else {
      this.busy.delete(who.id);
      if (this.browsers().some((other) => other !== socket)) return;
      for (const yamper of this.ctx.getWebSockets("yamper")) this.send(yamper, { t: "watch", on: false });
    }
  }

  /** Only while someone looks: is everyone really still there? */
  override async alarm(): Promise<void> {
    // A page that vanished without a word must not keep every Yamper telling its details.
    for (const socket of this.browsers()) {
      if (now() - this.lastSign(socket) <= SILENT) continue;
      this.close(socket, 4002, "no sign of life");
      this.left(socket);
    }
    if (!this.browsers().length) return;
    for (const socket of this.ctx.getWebSockets("yamper").filter(open)) {
      const { asked } = about(socket) as Yamper;
      const last = this.lastSign(socket);
      const noHello = asked > last && now() - asked >= FIRST_WORD;
      if (noHello || now() - last > SILENT) {
        this.close(socket, 4002, "no sign of life");
        this.left(socket);
      }
    }
    await this.ctx.storage.setAlarm(now() + LOOK_AGAIN);
  }

  // --- Apps ---

  private accounts(): Map<string, string> {
    const rows = this.sql.exec("SELECT app, account FROM apps").toArray();
    return new Map(rows.map((row) => [String(row.app), String(row.account)]));
  }

  private async useApp(id: string, message: Data): Promise<unknown> {
    const minute = Math.floor(now() / 60_000);
    this.calls = this.calls.minute === minute ? { minute, count: this.calls.count + 1 } : { minute, count: 1 };
    if (this.calls.count > APP_CALLS) return { problem: "That was a lot. Try again in a minute." };
    const state = JSON.parse(String(this.row(id)?.state ?? "{}")) as Data;
    const timezone = typeof state.timezone === "string" && state.timezone ? state.timezone : "UTC";
    return runTool(this.env, this.name(), this.accounts(), message.do, message.with, timezone);
  }

  private name(): string {
    const { name } = this.ctx.id;
    if (!name) throw new Error("a household without a name");
    return name;
  }

  async startApp(app: App, back: string): Promise<string> {
    return connectApp(this.env, this.name(), app, back);
  }

  /** After someone comes back from an app: what works now? */
  async checkApps(): Promise<string[]> {
    const accounts = await findAccounts(this.env, this.name());
    this.sql.exec("DELETE FROM apps");
    for (const [app, account] of accounts) this.sql.exec("INSERT INTO apps (app, account) VALUES (?, ?)", app, account);
    this.tellApps();
    return this.apps();
  }

  async stopApp(app: App): Promise<void> {
    const account = this.accounts().get(app);
    if (!account) return;
    await disconnectApp(this.env, account);
    this.sql.exec("DELETE FROM apps WHERE app = ?", app);
    this.tellApps();
  }

  private tellApps(): void {
    const message = { t: "apps", on: this.apps() };
    this.tell(message);
    for (const yamper of this.ctx.getWebSockets("yamper")) this.send(yamper, message);
  }

  // --- What the rest of the server asks ---

  async welcome(id: string): Promise<void> {
    this.sql.exec("INSERT OR IGNORE INTO yampers (id, seen) VALUES (?, ?)", id, now());
    this.tell({ t: "new", id });
  }

  async kick(email: string): Promise<void> {
    for (const socket of this.ctx.getWebSockets("browser")) {
      if ((about(socket) as Browser).email === email) this.close(socket, 4003, "no longer in this household");
    }
  }

  async erase(): Promise<void> {
    for (const account of this.accounts().values()) {
      await disconnectApp(this.env, account).catch((error: unknown) => {
        if (!(error instanceof Refused)) throw error;
      });
    }
    await this.ctx.storage.deleteAll();
  }
}
