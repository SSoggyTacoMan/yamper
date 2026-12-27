/**
 * The apps of a household, through Composio. The key stays here; a Yamper never gets it.
 *
 * What a Yamper may do is this list and nothing else. It asks for "calendar_add", and the
 * request to Composio is built here from the few fields that are allowed. There is no field
 * for a guest or a recipient, because an invitation is also a message. Composio has tools to
 * send and to delete; their names are not in this file, so nothing can reach them.
 */

import { type Data, isData, parse, Refused } from "./util";

export const APPS = [
  "googlecalendar",
  "todoist",
  "gmail",
  "notion",
  "slack",
  "googledrive",
  "github",
  "linear",
  "spotify",
] as const;
export type App = (typeof APPS)[number];
export const isApp = (value: unknown): value is App => APPS.includes(value as App);

/** Which login each app uses, by app. On your own computer it comes from a file, as text. */
export function logins(env: Env): Partial<Record<App, string>> {
  const given: unknown = env.COMPOSIO_AUTH;
  const all = typeof given === "string" ? parse(given) : given;
  return isData(all) ? Object.fromEntries(APPS.filter((app) => all[app]).map((app) => [app, String(all[app])])) : {};
}

interface Tool {
  app: App;
  /** The tool of Composio. A function when a word decides between a few fixed ones. */
  slug: string | ((fields: Record<string, string>) => string);
  /** Builds the arguments. Everything that Yamper sent and is not used here is dropped. */
  ask: (fields: Record<string, string>, timezone: string) => Data;
  /** Keeps only what is needed to answer a question. */
  keep: (data: Data) => unknown;
}

const STAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/;

function stamp(value: string | undefined, what: string): string {
  const text = (value ?? "").replace(/(Z|[+-]\d{2}:?\d{2})$/, "");
  if (!STAMP.test(text)) throw new Refused(`${what} must look like 2026-12-26T15:00.`);
  return text.length === 16 ? `${text}:00` : text;
}

/** How far a place on earth is from UTC at some moment, such as +01:00. */
export function offset(local: string, timezone: string): string {
  const guess = new Date(`${local}Z`);
  const parts = new Intl.DateTimeFormat("en", { timeZone: timezone, timeZoneName: "longOffset" }).formatToParts(guess);
  const text = parts.find((part) => part.type === "timeZoneName")?.value.slice(3) ?? "";
  return text || "+00:00";
}

const plus = (local: string, minutes: number) =>
  new Date(Date.parse(`${local}Z`) + minutes * 60_000).toISOString().slice(0, 19);

const list = (value: unknown): Data[] => (Array.isArray(value) ? value.filter(isData) : []);
const text = (value: unknown, most = 300) => (typeof value === "string" ? value.slice(0, most) : undefined);
const inner = (data: Data): Data => (isData(data.response_data) ? data.response_data : data);
const when = (value: unknown) => (isData(value) ? text(value.dateTime ?? value.date) : undefined);

const event = (item: Data) => ({
  title: text(item.summary),
  start: when(item.start),
  end: when(item.end),
  place: text(item.location),
});
const todo = (item: Data) => ({
  text: text(item.content),
  due: isData(item.due) ? text(item.due.string ?? item.due.date) : undefined,
});
const title = (page: Data) => {
  const found = isData(page.properties) ? Object.values(page.properties).filter(isData) : [];
  const words = list(found.find((property) => property.type === "title")?.title);
  return text(words.map((word) => word.plain_text ?? "").join("")) || text(page.title);
};

const song = (track: Data) => ({
  song: text(track.name),
  by: list(track.artists)
    .map((artist) => text(artist.name))
    .join(", "),
});

export const TOOLS: Record<string, Tool> = {
  calendar_read: {
    app: "googlecalendar",
    slug: "GOOGLECALENDAR_EVENTS_LIST",
    ask: ({ start, end, words }, timezone) => {
      const [from, to] = [stamp(start, "start"), stamp(end, "end")];
      return {
        calendarId: "primary",
        timeMin: from + offset(from, timezone),
        timeMax: to + offset(to, timezone),
        timeZone: timezone,
        singleEvents: true,
        orderBy: "startTime",
        maxResults: 20,
        ...(words ? { query: words } : {}),
      };
    },
    keep: (data) => ({ events: list(inner(data).items).map(event) }),
  },
  calendar_add: {
    app: "googlecalendar",
    slug: "GOOGLECALENDAR_CREATE_EVENT",
    ask: ({ title: name, start, end, place }, timezone) => {
      if (!name) throw new Refused("The event needs a title.");
      const from = stamp(start, "start");
      return {
        calendar_id: "primary",
        summary: name,
        start_datetime: from,
        end_datetime: end ? stamp(end, "end") : plus(from, 60),
        timezone,
        ...(place ? { location: place } : {}),
        // Nobody gets a mail about it, not even the owner of the calendar.
        send_updates: "none",
        exclude_organizer: true,
        create_meeting_room: false,
      };
    },
    keep: (data) => ({ added: event(inner(data)) }),
  },
  todo_read: {
    app: "todoist",
    slug: "TODOIST_GET_ALL_TASKS",
    ask: ({ filter }) => {
      const known = ["today", "overdue", "tomorrow"].filter((word) => (filter ?? "").toLowerCase().includes(word));
      return { limit: 30, ...(known.length ? { filter: known.join(" | ") } : {}) };
    },
    keep: (data) => ({ todos: list(inner(data).results ?? inner(data).tasks ?? inner(data).items).map(todo) }),
  },
  todo_add: {
    app: "todoist",
    slug: "TODOIST_CREATE_TASK",
    ask: ({ text: words, due }) => {
      if (!words) throw new Refused("The to-do needs a text.");
      return { content: words, ...(due ? { due_string: due, due_lang: "en" } : {}) };
    },
    keep: (data) => ({ added: todo(inner(data)) }),
  },
  notes_find: {
    app: "notion",
    slug: "NOTION_SEARCH_NOTION_PAGE",
    ask: ({ words }) => ({ query: words ?? "", page_size: 8, filter_value: "page" }),
    keep: (data) => ({
      pages: list(inner(data).results).map((page) => ({ page: text(page.id), title: title(page) })),
    }),
  },
  notes_read: {
    app: "notion",
    slug: "NOTION_GET_PAGE_MARKDOWN",
    ask: ({ page }) => {
      if (!/^[0-9a-f-]{32,36}$/i.test(page ?? "")) throw new Refused("Find the page first.");
      return { page_id: page };
    },
    keep: (data) => ({ text: text(inner(data).markdown ?? inner(data).content, 4000) }),
  },
  messages_read: {
    app: "slack",
    slug: "SLACK_SEARCH_MESSAGES",
    ask: ({ words }) => ({ query: words || "to:me", count: 10, sort: "timestamp", sort_dir: "desc" }),
    keep: (data) => {
      const found = inner(data).messages;
      return {
        messages: list(isData(found) ? found.matches : found).map((message) => ({
          from: text(message.username),
          text: text(message.text, 500),
          where: isData(message.channel) ? text(message.channel.name) : undefined,
        })),
      };
    },
  },
  mail_read: {
    app: "gmail",
    slug: "GMAIL_FETCH_EMAILS",
    ask: ({ search }) => ({
      query: search || "in:inbox newer_than:2d",
      max_results: 8,
      verbose: false,
      include_payload: false,
      include_spam_trash: false,
    }),
    keep: (data) => ({
      mails: list(inner(data).messages).map((mail) => ({
        from: text(mail.sender),
        subject: text(mail.subject),
        begins: text(isData(mail.preview) ? mail.preview.body : mail.snippet),
        when: text(mail.messageTimestamp),
      })),
    }),
  },
  files_find: {
    app: "googledrive",
    slug: "GOOGLEDRIVE_FIND_FILE",
    ask: ({ words }) => {
      if (!words) throw new Refused("Say which file.");
      return { q: words.replace(/['\\]/g, " "), pageSize: 8 };
    },
    keep: (data) => ({
      files: list(inner(data).files).map((file) => ({
        file: text(file.id),
        name: text(file.name),
        kind: text(file.mimeType)?.split(/[./]/).pop(),
        changed: text(file.modifiedTime),
      })),
    }),
  },
  files_read: {
    app: "googledrive",
    slug: "GOOGLEDRIVE_DOWNLOAD_FILE",
    ask: ({ file }) => {
      if (!/^[\w-]{10,80}$/.test(file ?? "")) throw new Refused("Find the file first.");
      return { fileId: file, mime_type: "text/plain" };
    },
    keep: (data) => {
      const content = inner(data).downloaded_file_content;
      const words = isData(content) ? (content.text ?? content.content) : content;
      return typeof words === "string" ? { text: text(words, 4000) } : { problem: "This file has no text to read." };
    },
  },
  github_read: {
    app: "github",
    slug: "GITHUB_SEARCH_ISSUES_AND_PULL_REQUESTS",
    ask: ({ search }) => ({ q: search || "is:open involves:@me", sort: "updated", order: "desc", per_page: 8 }),
    keep: (data) => ({
      found: list(inner(data).items).map((item) => ({
        title: text(item.title),
        number: item.number,
        where: text(item.repository_url)?.split("/").slice(-2).join("/"),
        by: isData(item.user) ? text(item.user.login) : undefined,
        state: text(item.state),
      })),
    }),
  },
  issues_read: {
    app: "linear",
    slug: ({ words }) => (words ? "LINEAR_SEARCH_ISSUES" : "LINEAR_LIST_LINEAR_ISSUES"),
    ask: ({ words }) => (words ? { query: words, first: 10 } : { assignee_id: "me", first: 15 }),
    keep: (data) => ({
      issues: list(inner(data).issues ?? inner(data).nodes).map((issue) => ({
        number: text(issue.identifier),
        title: text(issue.title),
        state: isData(issue.state) ? text(issue.state.name) : text(issue.state),
        due: text(issue.dueDate ?? issue.due_date),
      })),
    }),
  },
  music_read: {
    app: "spotify",
    slug: "SPOTIFY_GET_CURRENTLY_PLAYING_TRACK",
    ask: () => ({}),
    keep: (data) => {
      const item = inner(data).item;
      return isData(item) ? { ...song(item), playing: inner(data).is_playing === true } : { playing: false };
    },
  },
  // Finds the music first; runTool plays the best match.
  music_play: {
    app: "spotify",
    slug: ({ what }) => (what ? "SPOTIFY_SEARCH_FOR_ITEM" : "SPOTIFY_START_RESUME_PLAYBACK"),
    ask: ({ what }) => (what ? { q: what, type: ["track", "artist", "playlist"], limit: 3 } : {}),
    keep: () => ({ playing: true }),
  },
  music_control: {
    app: "spotify",
    slug: ({ do: what }) => (what === "next" ? "SPOTIFY_SKIP_TO_NEXT" : "SPOTIFY_PAUSE_PLAYBACK"),
    ask: () => ({}),
    keep: () => ({ done: true }),
  },
};

const problem = new Refused("The app did not answer. Try again in a moment.", 502);

async function composio(env: Env, method: string, path: string, data?: Data): Promise<Data> {
  if (!env.COMPOSIO_API_KEY) throw new Refused("Apps are not set up yet.", 503);
  const answer = await fetch(`${env.COMPOSIO_URL}/api/v3.1/${path}`, {
    method,
    headers: { "x-api-key": env.COMPOSIO_API_KEY, "Content-Type": "application/json" },
    body: data ? JSON.stringify(data) : undefined,
    signal: AbortSignal.timeout(20_000),
  }).catch(() => {
    throw problem;
  });
  if (!answer.ok) {
    console.error({ message: "composio refused", path: path.split("?")[0], status: answer.status });
    await answer.body?.cancel();
    throw problem;
  }
  const result: unknown = await answer.json().catch(() => null);
  if (!isData(result)) throw problem;
  return result;
}

/** Composio knows a household by this name, and by nothing else. */
const user = (household: string) => `household_${household}`;

export async function runTool(
  env: Env,
  household: string,
  accounts: Map<string, string>,
  name: unknown,
  fields: unknown,
  timezone: string,
): Promise<unknown> {
  const tool = Object.hasOwn(TOOLS, String(name)) ? TOOLS[String(name)] : undefined;
  const account = tool && accounts.get(tool.app);
  if (!tool || !account) return { problem: "This is not possible." };
  const given: Record<string, string> = {};
  for (const [key, value] of Object.entries(isData(fields) ? fields : {})) {
    if (typeof value === "string") given[key] = value.slice(0, 500);
  }
  const run = async (slug: string, ask: Data) =>
    composio(env, "POST", `tools/execute/${slug}`, {
      user_id: user(household),
      connected_account_id: account,
      arguments: ask,
    });
  try {
    const result = await run(typeof tool.slug === "string" ? tool.slug : tool.slug(given), tool.ask(given, timezone));
    if (result.successful !== true) return { problem: "The app did not accept that." };
    const data = isData(result.data) ? result.data : {};
    if (name === "music_play" && given.what) return await play(given.what, inner(data), run);
    return tool.keep(data);
  } catch (error) {
    if (error instanceof Refused) return { problem: error.message };
    console.error({ message: "app failed", tool: String(name), error: error instanceof Error ? error.name : "?" });
    return { problem: "The app did not answer." };
  }
}

/** Plays the best match: a song by name, or else the artist or playlist. */
async function play(what: string, found: Data, run: (slug: string, ask: Data) => Promise<Data>): Promise<unknown> {
  const first = (kind: string) => list(isData(found[kind]) ? found[kind].items : undefined)[0];
  const [track, artist, playlist] = [first("tracks"), first("artists"), first("playlists")];
  const same = (item?: Data) => text(item?.name)?.toLowerCase() === what.toLowerCase();
  const pick = same(artist) ? artist : /playlist|music|songs/i.test(what) ? (playlist ?? track) : (track ?? artist ?? playlist);
  if (typeof pick?.uri !== "string") return { problem: "Nothing found with that name." };
  const result = await run("SPOTIFY_START_RESUME_PLAYBACK", pick === track ? { uris: [pick.uri] } : { context_uri: pick.uri });
  if (result.successful !== true) return { problem: "Spotify only plays with Premium, on a device where it is open." };
  return { playing: true, ...song(pick) };
}

/** Where someone logs in to an app. */
export async function connectApp(env: Env, household: string, app: App, back: string): Promise<string> {
  const login = logins(env)[app];
  if (!login) throw new Refused("This app is not set up yet.", 503);
  const link = await composio(env, "POST", "connected_accounts/link", {
    auth_config_id: login,
    user_id: user(household),
    callback_url: back,
  });
  if (typeof link.redirect_url !== "string") throw problem;
  return link.redirect_url;
}

/** The connections that work right now, newest first for every app. */
export async function findAccounts(env: Env, household: string): Promise<Map<string, string>> {
  const query = new URLSearchParams({ user_ids: user(household), statuses: "ACTIVE", limit: "50" });
  const answer = await composio(env, "GET", `connected_accounts?${query}`);
  const accounts = new Map<string, string>();
  for (const item of list(answer.items)) {
    const app = isData(item.toolkit) ? item.toolkit.slug : undefined;
    // Composio filters by user already. Checking again costs nothing.
    if (item.user_id !== undefined && item.user_id !== user(household)) continue;
    if (isApp(app) && typeof item.id === "string" && !accounts.has(app)) accounts.set(app, item.id);
  }
  return accounts;
}

export async function disconnectApp(env: Env, account: string): Promise<void> {
  await composio(env, "DELETE", `connected_accounts/${encodeURIComponent(account)}?revoke_on_delete=true`);
}
