/** The front door: who is it, may they, and to which household does it go? */

import { change, overview } from "./admin";
import { isApp } from "./apps";
import { cookie, isLocal, leave, type Person, sendCode, useCode, whoIs } from "./auth";
import { changeFamily, family, invitations, needsRoom, needsYamper } from "./family";
import { body, connection, fingerprint, json, limit, Refused, same } from "./util";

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
  const from = connection(request);
  await limit(env.DB, `lobby:${from}`, 30, 600, "Too many tries.");
  const net = request.headers.get("X-Yamper-Dial") === "1" ? from : ""; // older ones only know codes
  return env.LOBBY.getByName("lobby").fetch(
    forward(request, { "X-Yamper": id, "X-Hash": hash, "X-Net": net, "X-From": from }),
  );
}

async function pair(env: Env, person: Person, from: string, value: unknown): Promise<Response> {
  const code = typeof value === "string" ? value.toUpperCase().replace(/[^A-Z0-9]/g, "") : "";
  await limit(env.DB, `pair:${person.email}`, 10, 600, "Too many tries. Wait ten minutes and try again.");
  // Making another account does not give more tries.
  await limit(env.DB, `pair-from:${from}`, 30, 600, "Too many tries. Wait ten minutes and try again.");
  const id = code.length === 4 ? await env.LOBBY.getByName("lobby").claim(code, person.household) : null;
  if (!id) throw new Refused("That’s not it. Look at its eyes and try again.", 404);
  await env.DB.prepare("DELETE FROM limits WHERE key = ?").bind(`pair:${person.email}`).run();
  return json({ id });
}

async function api(env: Env, ctx: ExecutionContext, request: Request, url: URL): Promise<Response> {
  const path = url.pathname.slice(5);
  if (path === "device") return device(env, request);
  if ((request.method !== "GET" || path === "live") && !fromHere(request)) throw new Refused("Not from here.", 403);

  if (path === "door") return json({ check: isLocal(env, request) ? "" : env.TURNSTILE_SITEKEY });
  if (path === "login" && request.method === "POST") {
    return json({ ok: true, ...(await sendCode(env, ctx, request, await body(request))) });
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
  if (path === "me") {
    const { email, admin } = person;
    return json({ email, admin, local: isLocal(env, request), invitations: await invitations(env, email) });
  }
  if (path === "household") {
    if (request.method === "POST") {
      await changeFamily(env, person, await body(request));
      return json({ ok: true });
    }
    return json(await family(env, person));
  }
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
      await needsRoom(env, person.household);
      const id = await env.LOBBY.getByName("lobby").pick(String(data.face), person.household);
      if (!id) throw new Refused("Then that was another Yamper. Type the code from my eyes.", 404);
      return json({ id });
    }
    if (path === "pair") {
      await needsRoom(env, person.household);
      return pair(env, person, connection(request), data.code);
    }
    if (path === "apps/check" || path === "apps/connect") {
      await needsYamper(env, person.household);
      await limit(env.DB, `apps:${person.household}`, 60, 3600, "That’s a lot at once. Wait an hour and try again.");
    }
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
