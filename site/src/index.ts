/** The front door: who is it, may they, and to which household does it go? */

import { change, overview } from "./admin";
import { isApp } from "./apps";
import { cookie, isLocal, leave, type Person, sendCode, useCode, whoIs } from "./auth";
import { body, fingerprint, json, limit, Refused, same } from "./util";

export { Household } from "./household";
export { Lobby } from "./lobby";

const KEY = /^Yamper ([0-9a-f]{24})\.([A-Za-z0-9_-]{40,60})$/;

/** Another website can make a browser send its cookie, but it cannot hide where it is from. */
function fromHere(request: Request): boolean {
  return request.headers.get("Origin") === new URL(request.url).origin;
}

const wantsSocket = (request: Request) => request.headers.get("Upgrade")?.toLowerCase() === "websocket";

function forward(request: Request, headers: Record<string, string>): Request {
  return new Request(request.url, { headers: { Upgrade: "websocket", ...headers } });
}

/** The internet connection of someone. Devices at one home share the first half of a long address. */
function connection(request: Request): string {
  const from = request.headers.get("CF-Connecting-IP") ?? "local";
  if (from === "::1" || from.startsWith("127.")) return "local";
  if (!from.includes(":")) return from;
  const [start = "", end] = from.toLowerCase().split("::");
  const front = start ? start.split(":") : [];
  const back = end ? end.split(":") : [];
  const gap = end === undefined ? 0 : Math.max(8 - front.length - back.length, 0);
  const groups = [...front, ...Array<string>(gap).fill("0"), ...back];
  return groups.slice(0, 4).map((group) => group.replace(/^0+(?=.)/, "")).join(":");
}

/** A Yamper. Only the household that it belongs to can get it. */
async function device(env: Env, request: Request): Promise<Response> {
  const [, id, secret] = KEY.exec(request.headers.get("Authorization") ?? "") ?? [];
  if (!id || !secret || !wantsSocket(request)) throw new Refused("Who are you?", 401);
  const hash = await fingerprint(secret);
  const known = await env.DB.prepare("SELECT hash, household FROM yampers WHERE id = ?")
    .bind(id)
    .first<{ hash: string; household: string }>();
  if (known) {
    if (!same(known.hash, hash)) throw new Refused("Who are you?", 401);
    return env.HOUSEHOLD.getByName(known.household).fetch(forward(request, { "X-Yamper": id }));
  }
  const from = request.headers.get("CF-Connecting-IP") ?? "local";
  await limit(env.DB, `lobby:${from}`, 30, 600, "Too many tries.");
  const net = request.headers.get("X-Yamper-Dial") === "1" ? connection(request) : ""; // older ones only know codes
  return env.LOBBY.getByName("lobby").fetch(forward(request, { "X-Yamper": id, "X-Hash": hash, "X-Net": net }));
}

async function pair(env: Env, person: Person, value: unknown): Promise<Response> {
  const code = typeof value === "string" ? value.toUpperCase().replace(/[^A-Z0-9]/g, "") : "";
  await limit(env.DB, `pair:${person.email}`, 10, 600, "Too many tries. Wait ten minutes and try again.");
  const id = code.length === 4 ? await env.LOBBY.getByName("lobby").claim(code, person.household) : null;
  if (!id) throw new Refused("That’s not it. Look at its eyes and try again.", 404);
  await env.DB.prepare("DELETE FROM limits WHERE key = ?").bind(`pair:${person.email}`).run();
  return json({ id });
}

async function api(env: Env, ctx: ExecutionContext, request: Request, url: URL): Promise<Response> {
  const path = url.pathname.slice(5);
  if (path === "device") return device(env, request);
  if ((request.method !== "GET" || path === "live") && !fromHere(request)) throw new Refused("Not from here.", 403);

  if (path === "login" && request.method === "POST") {
    return json({ ok: true, ...(await sendCode(env, ctx, request, (await body(request)).email)) });
  }
  if (path === "login/check" && request.method === "POST") {
    const { email, code } = await body(request);
    return json({ ok: true }, 200, { "Set-Cookie": cookie(request, await useCode(env, email, code)) });
  }
  if (path === "logout" && request.method === "POST") {
    await leave(env, request);
    return json({ ok: true }, 200, { "Set-Cookie": cookie(request, "") });
  }

  const person = await whoIs(env, request);
  if (!person) throw new Refused("Log in first.", 401);
  const home = env.HOUSEHOLD.getByName(person.household);
  if (path === "me") return json({ email: person.email, admin: person.admin, local: isLocal(env, request) });
  if (path === "eyes" && isLocal(env, request)) return json({ codes: await env.LOBBY.getByName("lobby").codes() });
  if (path === "live" && wantsSocket(request)) return home.fetch(forward(request, { "X-Email": person.email }));
  if (path === "admin") {
    // Not "forbidden": nobody else has to know that this page exists.
    if (!person.admin) throw new Refused("Not found.", 404);
    if (request.method === "POST") await change(env, await body(request));
    return json(await overview(env));
  }
  if (request.method === "POST") {
    const data = await body(request);
    if (path === "pair/near") {
      return json({ found: await env.LOBBY.getByName("lobby").near(connection(request), person.household) });
    }
    if (path === "pair/face") {
      const id = await env.LOBBY.getByName("lobby").pick(String(data.face), person.household);
      if (!id) throw new Refused("Then that was another Yamper. Type the code from my eyes.", 404);
      return json({ id });
    }
    if (path === "pair") return pair(env, person, data.code);
    if (path === "apps/check") return json({ on: await home.checkApps() });
    if (path === "apps/connect" && isApp(data.app)) {
      return json({ url: await home.startApp(data.app, `${url.origin}/back/app?app=${data.app}`) });
    }
    if (path === "apps/disconnect" && isApp(data.app)) {
      await home.stopApp(data.app);
      return json({ ok: true });
    }
  }
  throw new Refused("Not found.", 404);
}

export default {
  async fetch(request, env, ctx): Promise<Response> {
    const url = new URL(request.url);
    try {
      return await api(env, ctx, request, url);
    } catch (error) {
      if (error instanceof Refused) return json({ error: error.message }, error.status);
      // An error from an object arrives as a copy: only its name and message are left.
      if (error instanceof Error && error.name === "Refused") return json({ error: error.message }, 400);
      // Never the message or the address: they could have something private in them.
      console.error({ message: "request failed", path: url.pathname, error: error instanceof Error ? error.name : "?" });
      return json({ error: "Something went wrong here. Try again in a moment." }, 500);
    }
  },
} satisfies ExportedHandler<Env>;
