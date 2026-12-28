/**
 * Where a Yamper without a home waits, with a code on its eyes.
 *
 * A code lives ten minutes and works once. Only someone who is logged in can try one, and
 * after too many wrong ones every code is replaced, so guessing never gets closer.
 *
 * Someone who is on the same internet connection does not have to type it: the Yamper asks
 * for a press on its dial, and then the person says which face its eyes show. The press proves
 * that someone holds this Yamper, and the face that it is the one they are looking at: a program
 * that pretends to be a Yamper can press by itself, but cannot change the eyes of the real one.
 * The address that shows the connection stays with the open socket only.
 */

import { DurableObject } from "cloudflare:workers";
import { now, randomText } from "./util";

const LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // nothing that looks like something else
const MINUTES = 10;
const WRONG_GUESSES = 20;
const ROOM = 200;
const ROOM_EACH = 10; // from one internet connection
const ASK_SECONDS = 12; // the page looks again every three seconds
const PICK_SECONDS = 60;
export const FACES = ["love", "excited", "dizzy", "cool"] as const; // hearts, stars, swirls, sunglasses

type Question = { key: string; household: string; until: number; face?: string };
type Guest = { id: string; hash: string; code: string; until: number; net: string; from: string; ask?: Question | undefined };
export type Found = "none" | "ask" | "pick" | "many";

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

  private show(socket: WebSocket, { id, hash, net, from }: Pick<Guest, "id" | "hash" | "net" | "from">): void {
    const code = this.newCode();
    socket.serializeAttachment({ id, hash, code, until: now() + MINUTES * 60_000, net, from } satisfies Guest);
    socket.send(JSON.stringify({ t: "code", code, seconds: MINUTES * 60 }));
  }

  override async fetch(request: Request): Promise<Response> {
    if (this.guests().length >= ROOM) return new Response("full", { status: 503 });
    const [id, hash] = [request.headers.get("X-Yamper") ?? "", request.headers.get("X-Hash") ?? ""];
    const from = request.headers.get("X-From") ?? "";
    const others = this.guests().map((socket) => this.guest(socket)).filter((guest) => guest.from === from && guest.id !== id);
    if (others.length >= ROOM_EACH) return new Response("full", { status: 503 });
    for (const old of this.ctx.getWebSockets(id)) old.close(4001, "a newer connection");
    const { 0: client, 1: server } = new WebSocketPair();
    this.ctx.acceptWebSocket(server, [id]);
    this.show(server, { id, hash, net: request.headers.get("X-Net") ?? "", from });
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
        for (const other of this.guests()) this.show(other, this.guest(other));
      }
      return null;
    }
    return this.move(socket, household);
  }

  /** Is there one Yamper on this connection? Then it asks for a press on its dial. */
  near(net: string, household: string): Found {
    const here = this.guests().filter((socket) => {
      const guest = this.guest(socket);
      return net && guest.net === net && guest.code && guest.until > now();
    });
    const [socket] = here;
    if (!socket || here.length > 1) return socket ? "many" : "none";
    const guest = this.guest(socket);
    const old = guest.ask && guest.ask.until > now() ? guest.ask : undefined;
    if (old && old.household !== household) {
      this.onlyCode(socket); // whose is it? The code tells.
      return "none";
    }
    if (old?.face) return "pick";
    const key = old?.key ?? randomText(LETTERS, 12);
    socket.serializeAttachment({ ...guest, ask: { key, household, until: now() + ASK_SECONDS * 1000 } } satisfies Guest);
    socket.send(JSON.stringify({ t: "ask", k: key, seconds: ASK_SECONDS }));
    return "ask";
  }

  private onlyCode(socket: WebSocket): void {
    socket.serializeAttachment({ ...this.guest(socket), net: "", ask: undefined } satisfies Guest);
    socket.send(JSON.stringify({ t: "hide" }));
  }

  /** Someone says which face they see. One try, because there are only four. */
  async pick(face: string, household: string): Promise<string | null> {
    const socket = this.guests().find((other) => {
      const { ask, until } = this.guest(other);
      return ask?.face && ask.household === household && Math.min(ask.until, until) > now();
    });
    if (!socket) return null;
    if (this.guest(socket).ask?.face === face) return this.move(socket, household);
    this.onlyCode(socket);
    return null;
  }

  private async move(socket: WebSocket, household: string): Promise<string> {
    const guest = this.guest(socket);
    socket.serializeAttachment({ ...guest, code: "", until: 0, ask: undefined } satisfies Guest); // before anything else: it works once
    await this.env.DB.prepare("INSERT INTO yampers (id, hash, household, created) VALUES (?, ?, ?, ?)")
      .bind(guest.id, guest.hash, household, now())
      .run();
    await this.env.HOUSEHOLD.getByName(household).welcome(guest.id);
    socket.send(JSON.stringify({ t: "paired" }));
    socket.close(1000, "go home");
    return guest.id;
  }

  /** A guest can say one thing: its dial was pressed, for the question that is still open. */
  override async webSocketMessage(socket: WebSocket, message: string | ArrayBuffer): Promise<void> {
    if (typeof message !== "string" || message.length > 100) return;
    let said: { t?: unknown; k?: unknown } | null;
    try {
      said = JSON.parse(message) as typeof said;
    } catch {
      return;
    }
    const guest = this.guest(socket);
    const { ask, until } = guest;
    if (said?.t !== "press" || !ask || ask.face || said.k !== ask.key || Math.min(ask.until, until) <= now()) return;
    const face = FACES[crypto.getRandomValues(new Uint8Array(1))[0]! % FACES.length]!;
    socket.serializeAttachment({ ...guest, ask: { ...ask, face, until: now() + PICK_SECONDS * 1000 } } satisfies Guest);
    socket.send(JSON.stringify({ t: "show", k: ask.key, face, seconds: PICK_SECONDS }));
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
