import { env } from "cloudflare:test";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { offset, TOOLS } from "../src/apps";
import source from "../src/apps.ts?raw";
import type { Data } from "../src/util";
import { BOSS, families, Person, Yamper } from "./tools";

type Call = { method: string; path: string; key: string | null; data: Data };
let calls: Call[] = [];
let answer: (call: Call) => unknown = () => ({});

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const { pathname, search } = new URL(url);
    const headers = new Headers(init.headers);
    const call = {
      method: init.method ?? "GET",
      path: pathname.replace("/api/v3.1/", "") + search,
      key: headers.get("x-api-key"),
      data: init.body ? (JSON.parse(String(init.body)) as Data) : {},
    };
    calls.push(call);
    const result = answer(call);
    return result instanceof Response ? result : Response.json(result);
  });
});
afterEach(() => vi.unstubAllGlobals());

const connected = (...apps: string[]) => (call: Call) =>
  call.path.startsWith("connected_accounts?")
    ? { items: apps.map((slug) => ({ id: `ca_${slug}`, toolkit: { slug } })) }
    : { successful: true, data: {} };

async function household(...apps: string[]) {
  const boss = await new Person(BOSS).login();
  const yamper = await new Yamper().join(boss);
  answer = connected(...apps);
  await boss.ask("apps/check", {});
  yamper.tell({ t: "now", s: { timezone: "Europe/Amsterdam" } });
  let n = 0;
  const use = async (name: string, fields: Data) => {
    n += 1;
    yamper.tell({ t: "app", n, do: name, with: fields });
    return (await yamper.find({ t: "app", n })).r as Data;
  };
  return { boss, yamper, use };
}

describe("what Yamper may do", () => {
  it("is reading, adding an event or a to-do, and playing music", () => {
    const slugs = Object.values(TOOLS).flatMap(({ slug }) =>
      typeof slug === "string" ? slug : [slug({}), slug({ words: "x", what: "x", do: "next" })],
    );
    expect(slugs).toEqual([
      "GOOGLECALENDAR_EVENTS_LIST",
      "GOOGLECALENDAR_CREATE_EVENT",
      "TODOIST_GET_ALL_TASKS",
      "TODOIST_CREATE_TASK",
      "NOTION_SEARCH_NOTION_PAGE",
      "NOTION_GET_PAGE_MARKDOWN",
      "SLACK_SEARCH_MESSAGES",
      "GMAIL_FETCH_EMAILS",
      "GOOGLEDRIVE_FIND_FILE",
      "GOOGLEDRIVE_DOWNLOAD_FILE",
      "GITHUB_SEARCH_ISSUES_AND_PULL_REQUESTS",
      "LINEAR_LIST_LINEAR_ISSUES",
      "LINEAR_SEARCH_ISSUES",
      "SPOTIFY_GET_CURRENTLY_PLAYING_TRACK",
      "SPOTIFY_START_RESUME_PLAYBACK",
      "SPOTIFY_SEARCH_FOR_ITEM",
      "SPOTIFY_PAUSE_PLAYBACK",
      "SPOTIFY_SKIP_TO_NEXT",
    ]);
    for (const [slug] of source.matchAll(/\b[A-Z]+(?:_[A-Z]+){2,}\b/g)) {
      expect(slug).not.toMatch(/SEND|DELETE|REMOVE|UPDATE|PATCH|REPLY|FORWARD|DRAFT|TRASH|INVITE|POST|CLOSE|ARCHIVE/);
    }
  });

  it("nothing else reaches Composio, whatever a Yamper asks", async () => {
    const { use } = await household("googlecalendar", "gmail");
    calls = [];
    for (const name of ["GMAIL_SEND_EMAIL", "mail_send", "calendar_delete", "constructor", "__proto__", "toString", "todo_add"]) {
      expect(await use(name, { to: "x@example.com" })).toEqual({ problem: "This is not possible." });
    }
    expect(calls).toEqual([]);
  });

  it("an event never has guests and never sends a mail", async () => {
    const { use } = await household("googlecalendar");
    calls = [];
    await use("calendar_add", {
      title: "Dentist",
      start: "2026-12-28T15:00",
      attendees: "eve@example.com",
      send_updates: "all",
      description: "x",
      calendar_id: "someone@else.com",
    });
    expect(calls).toHaveLength(1);
    expect(calls[0]!.path).toBe("tools/execute/GOOGLECALENDAR_CREATE_EVENT");
    expect(calls[0]!.data.arguments).toEqual({
      calendar_id: "primary",
      summary: "Dentist",
      start_datetime: "2026-12-28T15:00:00",
      end_datetime: "2026-12-28T16:00:00",
      timezone: "Europe/Amsterdam",
      send_updates: "none",
      exclude_organizer: true,
      create_meeting_room: false,
    });
  });
});

describe("answers", () => {
  it("have only what is needed, in the time of the house", async () => {
    const { use } = await household("googlecalendar", "todoist", "gmail");
    answer = () => ({
      successful: true,
      data: { items: [{ summary: "Swimming", start: { dateTime: "a" }, attendees: [{ email: "private@example.com" }] }] },
    });
    expect(await use("calendar_read", { start: "2026-07-01T00:00", end: "2026-07-02T00:00" })).toEqual({
      events: [{ title: "Swimming", start: "a" }],
    });
    expect(calls.at(-1)!.data.arguments).toMatchObject({ timeMin: "2026-07-01T00:00:00+02:00", singleEvents: true });
    answer = () => ({ successful: true, data: { results: [{ content: "Milk", due: { string: "today" }, id: 1 }] } });
    expect(await use("todo_read", { filter: "today | delete everything" })).toEqual({ todos: [{ text: "Milk", due: "today" }] });
    expect(calls.at(-1)!.data.arguments).toEqual({ limit: 30, filter: "today" });
    answer = () => ({ successful: true, data: { messages: [{ sender: "Bank", subject: "Hi", attachmentList: ["secret"] }] } });
    expect(await use("mail_read", {})).toEqual({ mails: [{ from: "Bank", subject: "Hi" }] });
  });

  it("music: the artist by name, or else the song", async () => {
    const { use } = await household("spotify");
    const found = {
      tracks: { items: [{ name: "Yellow", uri: "spotify:track:1", artists: [{ name: "Coldplay" }] }] },
      artists: { items: [{ name: "Coldplay", uri: "spotify:artist:2" }] },
    };
    answer = (call) => ({ successful: true, data: call.path.endsWith("SEARCH_FOR_ITEM") ? found : {} });
    expect(await use("music_play", { what: "yellow" })).toMatchObject({ playing: true, song: "Yellow", by: "Coldplay" });
    expect(calls.at(-1)!.data.arguments).toEqual({ uris: ["spotify:track:1"] });
    await use("music_play", { what: "coldplay" });
    expect(calls.at(-1)!.data.arguments).toEqual({ context_uri: "spotify:artist:2" });
    await use("music_control", { do: "delete everything" });
    expect(calls.at(-1)!.path).toBe("tools/execute/SPOTIFY_PAUSE_PLAYBACK");
  });

  it("failures are a sentence and never the text of the error", async () => {
    const { use } = await household("todoist");
    answer = () => new Response("secret details", { status: 500 });
    expect(await use("todo_read", {})).toEqual({ problem: "The app did not answer. Try again in a moment." });
    answer = () => ({ successful: false, error: "secret details", data: {} });
    expect(await use("todo_add", { text: "Milk" })).toEqual({ problem: "The app did not accept that." });
    expect(await use("todo_add", {})).toEqual({ problem: "The to-do needs a text." });
  });

  it("stop when it is too much", async () => {
    const { use } = await household("todoist");
    const results = [];
    for (let i = 0; i < 31; i++) results.push(await use("todo_read", {}));
    expect(JSON.stringify(results.at(-1))).toContain("That was a lot");
  });

  it("know summer and winter time", () => {
    expect(offset("2026-01-10T12:00:00", "Europe/Amsterdam")).toBe("+01:00");
    expect(offset("2026-07-10T12:00:00", "Europe/Amsterdam")).toBe("+02:00");
    expect(offset("2026-07-10T12:00:00", "UTC")).toBe("+00:00");
  });
});

describe("connections", () => {
  it("belong to the household, with a key that never leaves the server", async () => {
    const { boss, noor, home, nextDoor } = await families();
    const yamper = await new Yamper().join(boss);
    const hers = await new Yamper().join(noor);
    const [phone, noorLooks] = [await boss.look(), await noor.look()];
    answer = () => ({ redirect_url: "https://connect.composio.dev/link/1" });
    expect((await boss.ask("apps/connect", { app: "todoist" })).data).toEqual({ url: "https://connect.composio.dev/link/1" });
    expect(calls.at(-1)!.data).toMatchObject({
      user_id: `household_${home.id}`,
      auth_config_id: "ac_todo",
      callback_url: "http://localhost/back/app?app=todoist",
    });
    answer = connected("todoist");
    expect((await boss.ask("apps/check", {})).data).toEqual({ on: ["todoist"] });
    expect(calls.at(-1)!.path).toContain(`user_ids=household_${home.id}`);
    await yamper.find((m) => m.t === "apps" && (m.on as string[]).length);
    await phone.find((m) => m.t === "apps");
    expect(noorLooks.heard.some((m) => m.t === "apps")).toBe(false);
    hers.tell({ t: "app", n: 1, do: "todo_read", with: {} });
    expect((await hers.find({ t: "app", n: 1 })).r).toEqual({ problem: "This is not possible." });
    expect(calls.every((call) => call.key === "composio-secret")).toBe(true);
    expect(JSON.stringify([yamper.heard, hers.heard, phone.heard])).not.toContain("composio-secret");
    expect(nextDoor.id).not.toBe(home.id);

    answer = () => ({ success: true });
    await boss.ask("apps/disconnect", { app: "todoist" });
    expect(calls.at(-1)).toMatchObject({ method: "DELETE", path: "connected_accounts/ca_todoist?revoke_on_delete=true" });
    await yamper.find((m) => m.t === "apps" && !(m.on as string[]).length && yamper.heard.indexOf(m) > 0);
  });

  it("are not offered before they are set up", async () => {
    const boss = await new Person(BOSS).login();
    expect((await boss.look()).heard[0]?.offered).toEqual(["googlecalendar", "todoist", "gmail"]);
    await new Yamper().join(boss);
    const refused = await boss.ask("apps/connect", { app: "slack" });
    expect(refused).toMatchObject({ status: 400, data: { error: "This app is not set up yet." } });
    expect((await boss.ask("apps/connect", { app: "dropbox" })).status).toBe(404);
    expect(calls).toEqual([]);
    expect(env.COMPOSIO_AUTH).toBeTruthy();
  });
});
