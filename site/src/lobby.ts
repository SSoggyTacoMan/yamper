/**
 * Where a Yamper without a home waits, with a code on its eyes.
 *
 * A code lives ten minutes and works once. Only someone who is logged in can try one, and
 * after too many wrong ones every code is replaced, so guessing never gets closer.
 */

import { DurableObject } from "cloudflare:workers";
import { now, randomText } from "./util";

const LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // nothing that looks like something else
const MINUTES = 10;
const WRONG_GUESSES = 20;
const ROOM = 200;

type Guest = { id: string; hash: string; code: string; until: number };

export class Lobby extends DurableObject<Env> {
  private wrong = 0;

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("p", "o"));
  }

  private guests = () => this.ctx.getWebSockets().filter((socket) => socket.readyState === WebSocket.OPEN);
  private guest = (socket: WebSocket) => socket.deserializeAttachment() as Guest;

  private newCode(): string {
    const taken = new Set(this.guests().map((socket) => this.guest(socket)?.code));
    let code = "";
    while (!code || taken.has(code)) code = randomText(LETTERS, 4);
    return code;
  }

  private show(socket: WebSocket, id: string, hash: string): void {
    const code = this.newCode();
    socket.serializeAttachment({ id, hash, code, until: now() + MINUTES * 60_000 } satisfies Guest);
    socket.send(JSON.stringify({ t: "code", code, seconds: MINUTES * 60 }));
  }

  override async fetch(request: Request): Promise<Response> {
    if (this.guests().length >= ROOM) return new Response("full", { status: 503 });
    const [id, hash] = [request.headers.get("X-Yamper") ?? "", request.headers.get("X-Hash") ?? ""];
    for (const old of this.ctx.getWebSockets(id)) old.close(4001, "a newer connection");
    const { 0: client, 1: server } = new WebSocketPair();
    this.ctx.acceptWebSocket(server, [id]);
    this.show(server, id, hash);
    if ((await this.ctx.storage.getAlarm()) === null) await this.ctx.storage.setAlarm(now() + MINUTES * 60_000);
    return new Response(null, { status: 101, webSocket: client });
  }

  /** The codes on the eyes of simulated Yampers, only for trying the site on your own computer. */
  codes(): string[] {
    return this.guests()
      .map((socket) => this.guest(socket))
      .filter((guest) => guest.code && guest.until > now())
      .map((guest) => guest.code);
  }

  /** The Yamper with this code moves to the household. Returns its id, or null. */
  async claim(code: string, household: string): Promise<string | null> {
    const socket = this.guests().find((other) => this.guest(other).code === code && this.guest(other).until > now());
    if (!socket) {
      this.wrong += 1;
      if (this.wrong >= WRONG_GUESSES) {
        this.wrong = 0;
        for (const other of this.guests()) this.show(other, this.guest(other).id, this.guest(other).hash);
      }
      return null;
    }
    const guest = this.guest(socket);
    socket.serializeAttachment({ ...guest, code: "", until: 0 }); // before anything else: it works once
    await this.env.DB.prepare("INSERT INTO yampers (id, hash, household, created) VALUES (?, ?, ?, ?)")
      .bind(guest.id, guest.hash, household, now())
      .run();
    await this.env.HOUSEHOLD.getByName(household).welcome(guest.id);
    socket.send(JSON.stringify({ t: "paired" }));
    socket.close(1000, "go home");
    return guest.id;
  }

  override async webSocketMessage(): Promise<void> {
    // A guest has nothing to say yet.
  }

  override async webSocketClose(socket: WebSocket): Promise<void> {
    socket.close();
  }

  override async alarm(): Promise<void> {
    for (const socket of this.guests()) if (this.guest(socket).until <= now()) socket.close(1000, "too late");
    const next = Math.min(...this.guests().map((socket) => this.guest(socket).until));
    if (Number.isFinite(next)) await this.ctx.storage.setAlarm(Math.max(next, now() + 1000));
  }
}
