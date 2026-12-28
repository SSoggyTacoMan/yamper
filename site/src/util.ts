/** Small things that every part of the server needs. */

export const now = () => Date.now();
const encoder = new TextEncoder();

export const json = (data: unknown, status = 200, headers: Record<string, string> = {}) =>
  Response.json(data, { status, headers: { "Cache-Control": "no-store", ...headers } });

/** An error whose message is meant for the person on the website. */
export class Refused extends Error {
  override name = "Refused";
  constructor(
    message: string,
    readonly status = 400,
  ) {
    super(message);
  }
}

export async function fingerprint(text: string): Promise<string> {
  const hash = await crypto.subtle.digest("SHA-256", encoder.encode(text));
  return [...new Uint8Array(hash)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function same(a: string, b: string): boolean {
  const [one, two] = [encoder.encode(a), encoder.encode(b)];
  return one.byteLength === two.byteLength && crypto.subtle.timingSafeEqual(one, two);
}

export function randomText(alphabet: string, length: number): string {
  // Bytes that would make the first characters more likely are thrown away.
  const limit = 256 - (256 % alphabet.length);
  let text = "";
  while (text.length < length) {
    for (const byte of crypto.getRandomValues(new Uint8Array(length * 2))) {
      if (byte < limit && text.length < length) text += alphabet[byte % alphabet.length];
    }
  }
  return text;
}

/** The internet connection of someone. Devices at one home share the first half of a long address. */
export function connection(request: Request): string {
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

export const randomId = (length = 24) => randomText("0123456789abcdefghijklmnopqrstuvwxyz", length);

/** Counts something, and refuses when it happens too often. */
export async function limit(db: D1Database, key: string, most: number, seconds: number, message: string) {
  const row = await db
    .prepare(
      `INSERT INTO limits (key, count, until) VALUES (?1, 1, ?2)
       ON CONFLICT (key) DO UPDATE SET
         count = CASE WHEN until < ?3 THEN 1 ELSE count + 1 END,
         until = CASE WHEN until < ?3 THEN ?2 ELSE until END
       RETURNING count`,
    )
    .bind(key, now() + seconds * 1000, now())
    .first<{ count: number }>();
  if ((row?.count ?? 1) > most) throw new Refused(message, 429);
}

export type Data = Record<string, unknown>;

export const isData = (value: unknown): value is Data =>
  typeof value === "object" && value !== null && !Array.isArray(value);

export async function body(request: Request): Promise<Data> {
  if (Number(request.headers.get("Content-Length") ?? 0) > 10_000) throw new Refused("That is too much.", 413);
  try {
    const data = await request.json();
    if (isData(data)) return data;
  } catch {
    // Falls through to the same answer.
  }
  throw new Refused("That did not work. Try again.");
}

export function parse(text: string | ArrayBuffer): Data | null {
  try {
    const data: unknown = JSON.parse(typeof text === "string" ? text : new TextDecoder().decode(text));
    return isData(data) ? data : null;
  } catch {
    return null;
  }
}
