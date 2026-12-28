/** Who is on the website: a code by email, no passwords. */

import { settle } from "./family";
import { connection, type Data, fingerprint, limit, now, randomId, randomText, Refused, same } from "./util";

const CODE_MINUTES = 10;
const TRIES = 5;
const SESSION_DAYS = 180;
const DAY = 86_400_000;
const NEW_A_DAY = 70; // codes for addresses that are not here yet, for the whole website together
const EMAIL = /^[^\s@<>"',;:()[\]\\]{1,64}@[a-z0-9.-]{1,180}\.[a-z]{2,}$/;

export interface Person {
  email: string;
  household: string;
  admin: boolean;
}

export function cleanEmail(value: unknown): string {
  const email = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (!EMAIL.test(email)) throw new Refused("Type your whole email address.");
  return email;
}

export const isAdmin = (env: Env, email: string) =>
  !!env.ADMIN_EMAIL && same(email, env.ADMIN_EMAIL.trim().toLowerCase());

/** Local means: started on this computer, with LOCAL in .dev.vars, and opened as localhost. */
export const isLocal = (env: Env, request: Request) =>
  String(env.LOCAL) === "yes" && ["localhost", "127.0.0.1"].includes(new URL(request.url).hostname);

/** Everyone may, except an address that the admin keeps out. */
async function mayEnter(env: Env, email: string): Promise<boolean> {
  if (isAdmin(env, email)) return true;
  return !(await env.DB.prepare("SELECT 1 FROM blocked WHERE email = ?").bind(email).first());
}

/** Is this a person with a browser? Turnstile knows. Without its key nobody gets in: open is not the default. */
async function checkPerson(env: Env, request: Request, proof: unknown): Promise<void> {
  if (isLocal(env, request)) return;
  const sure = async () => {
    if (!env.TURNSTILE_SECRET || typeof proof !== "string" || !proof || proof.length > 2048) return false;
    const answer = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ secret: env.TURNSTILE_SECRET, response: proof }),
      signal: AbortSignal.timeout(8000),
    });
    const { success, hostname } = await answer.json<{ success?: boolean; hostname?: string }>();
    return success === true && hostname === new URL(request.url).hostname;
  };
  if (!(await sure().catch(() => false))) {
    throw new Refused("I couldn’t check that you’re not a robot. Funny, coming from me. Try again.", 403);
  }
}

/** The answer is the same for everyone, and just as fast, so it does not tell who has an account. */
export async function sendCode(env: Env, ctx: ExecutionContext, request: Request, data: Data): Promise<{ code?: string }> {
  const email = cleanEmail(data.email);
  await limit(env.DB, `mail-ip:${connection(request)}`, 20, 3600, "Too many codes. Wait an hour and try again.");
  await checkPerson(env, request, data.proof);
  await limit(env.DB, `mail:${email}`, 5, 3600, "Too many codes. Wait an hour and try again.");
  if (isLocal(env, request)) return { code: await makeCode(env, email) };
  ctx.waitUntil(
    mail(env, email).catch((error: unknown) => {
      console.error({ message: "mail failed", error: error instanceof Error ? error.name : "?" });
    }),
  );
  return {};
}

async function makeCode(env: Env, email: string): Promise<string | undefined> {
  if (!(await mayEnter(env, email))) return undefined;
  const known = isAdmin(env, email) || (await env.DB.prepare("SELECT 1 FROM people WHERE email = ?").bind(email).first());
  if (!known) await limit(env.DB, "mail-new", NEW_A_DAY, 86_400, "Too many new people today. Try again tomorrow.");
  const code = randomText("0123456789", 6);
  await env.DB.prepare("INSERT OR REPLACE INTO codes (email, hash, expires, tries) VALUES (?, ?, ?, 0)")
    .bind(email, await fingerprint(`${email} ${code}`), now() + CODE_MINUTES * 60_000)
    .run();
  return code;
}

async function mail(env: Env, email: string): Promise<void> {
  const code = await makeCode(env, email);
  if (!code) return;
  const words = `Your code for Yamper is ${code}. It works once, for ${CODE_MINUTES} minutes.`;
  const message = {
    to: email,
    subject: `${code} is your code for Yamper`,
    text: `${words}\n\nDidn't ask for it? Then you can ignore this mail.`,
    html: `<p style="font:16px sans-serif">Your code for Yamper is</p><p style="font:700 34px sans-serif;letter-spacing:4px">${code}</p><p style="font:16px sans-serif">It works once, for ${CODE_MINUTES} minutes. Didn't ask for it? Then you can ignore this mail.</p>`,
  };
  await deliver(env, message);
}

export async function deliver(
  env: Pick<Env, "MAIL_FROM" | "EMAIL"> & { RESEND_API_KEY?: string },
  message: { to: string; subject: string; text: string; html: string },
): Promise<void> {
  if (!env.RESEND_API_KEY) {
    await env.EMAIL.send({ ...message, from: { email: env.MAIL_FROM, name: "Yamper" } });
    return;
  }
  const response = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify({ ...message, from: `Yamper <${env.MAIL_FROM}>` }),
    redirect: "error",
    signal: AbortSignal.timeout(8000),
  });
  await response.body?.cancel();
  if (!response.ok) throw new Error("Mail provider refused delivery");
}

export async function useCode(env: Env, address: unknown, value: unknown): Promise<string> {
  const email = cleanEmail(address);
  const code = typeof value === "string" ? value.replace(/\D/g, "") : "";
  const wrong = new Refused("That’s not the code. Look in the newest mail.", 403);
  // Counting first: two guesses at the same moment are two guesses.
  const row = await env.DB.prepare(
    "UPDATE codes SET tries = tries + 1 WHERE email = ? AND expires > ? AND tries < ? RETURNING hash",
  )
    .bind(email, now(), TRIES)
    .first<{ hash: string }>();
  if (!row || !same(row.hash, await fingerprint(`${email} ${code}`))) throw wrong;
  const used = await env.DB.prepare("DELETE FROM codes WHERE email = ? AND hash = ?").bind(email, row.hash).run();
  if (!used.meta.changes || !(await mayEnter(env, email))) throw wrong;
  await settle(env, email);

  const token = randomId(40);
  await env.DB.batch([
    env.DB.prepare("INSERT INTO sessions (hash, email, expires) VALUES (?, ?, ?)").bind(
      await fingerprint(token),
      email,
      now() + SESSION_DAYS * DAY,
    ),
    env.DB.prepare("DELETE FROM sessions WHERE expires < ?").bind(now()),
    env.DB.prepare("DELETE FROM codes WHERE expires < ?").bind(now()),
    env.DB.prepare("DELETE FROM limits WHERE until < ?").bind(now()),
  ]);
  return token;
}

const token = (request: Request) => /(?:^|;\s*)yamper=([a-z0-9]{40})(?:;|$)/.exec(request.headers.get("Cookie") ?? "")?.[1];

export function cookie(request: Request, value: string): string {
  const secure = new URL(request.url).protocol === "https:" ? "; Secure" : "";
  const age = value ? SESSION_DAYS * 86_400 : 0;
  return `yamper=${value}; HttpOnly; SameSite=Lax; Path=/; Max-Age=${age}${secure}`;
}

export async function whoIs(env: Env, request: Request): Promise<Person | null> {
  const value = token(request);
  if (!value) return null;
  const row = await env.DB.prepare(
    `SELECT s.email, p.household FROM sessions s JOIN people p ON p.email = s.email
     WHERE s.hash = ? AND s.expires > ?`,
  )
    .bind(await fingerprint(value), now())
    .first<{ email: string; household: string }>();
  return row && { email: row.email, household: row.household, admin: isAdmin(env, row.email) };
}

export async function leave(env: Env, request: Request): Promise<void> {
  const value = token(request);
  if (value) await env.DB.prepare("DELETE FROM sessions WHERE hash = ?").bind(await fingerprint(value)).run();
}
