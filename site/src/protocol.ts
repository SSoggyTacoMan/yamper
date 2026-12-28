/**
 * What may go through a household, and in which shape.
 *
 * Yamper checks every value again. This only makes sure that nothing strange or big is stored
 * and passed on to the other people in the house.
 */

import { type Data, isData } from "./util";

type Check = (value: unknown) => boolean;
const text =
  (most: number): Check =>
  (value) =>
    typeof value === "string" && value.length <= most;
const number =
  (low: number, high: number): Check =>
  (value) =>
    typeof value === "number" && value >= low && value <= high;
const flag: Check = (value) => typeof value === "boolean";
const color: Check = (value) => typeof value === "string" && /^#[0-9a-f]{6}$/.test(value);
const oneOf =
  (...values: string[]): Check =>
  (value) =>
    values.includes(value as string);

/** Settings: the website asks, and Yamper confirms. The names are those of Yamper. */
export const SETTINGS: Record<string, Check> = {
  robot_name: (value) => text(20)(value) && (value as string).trim() !== "",
  volume: number(0, 100),
  muted: flag,
  brightness: number(1, 100),
  tts_voice: text(40),
  playful: flag,
  moods: flag,
  learn_from_chat: flag,
  wake_word: text(20),
  idle_sleep_seconds: number(0, 86_400),
  brain: oneOf("everyday", "smart", "free", "chatgpt"),
  gpt_model: text(60),
  thinking: oneOf("auto", "quick", "deep"),
  monthly_limit: number(0.5, 1000),
  case_color: color,
  dial_color: color,
  timezone: text(60),
  speech_rate: number(0.5, 2),
  sounds: flag,
  talk_mode: oneOf("auto", "hold", "toggle"),
  talk_length: oneOf("short", "normal", "long"),
  follow_up_seconds: number(0, 30),
  led_effects: flag,
  idle_dim_seconds: number(0, 86_400),
  idle_shutdown_minutes: number(0, 10_080),
  web: flag,
  when_docked: oneOf("clock", "eyes", "sleep"),
};

const timers: Check = (value) =>
  Array.isArray(value) &&
  value.length <= 20 &&
  value.every((t) => Array.isArray(t) && t.length === 4 && typeof t[1] === "string" && Number.isFinite(t[2]));

const models: Check = (value) =>
  Array.isArray(value) &&
  value.length <= 12 &&
  value.every((m) => Array.isArray(m) && m.length === 2 && m.every((part) => text(60)(part)));

/** Facts: only Yamper can say them. */
const FACTS: Record<string, Check> = {
  version: text(40),
  battery: (value) => value === null || number(0, 100)(value),
  plugged: flag,
  wifi: text(40),
  bars: number(0, 3),
  asleep: flag,
  timers,
  ai: flag,
  gpt: flag,
  router: flag,
  models,
  plan_full: flag,
  used: number(0, 100_000),
  used_today: number(0, 100_000),
  plan_used: (value) => Array.isArray(value) && value.length === 2 && value.every(number(0, 1_000_000)),
  update: oneOf("ok", "installing", "failed", "undone", "ready"),
  update_news: (value) => Array.isArray(value) && value.length <= 5 && value.every(text(100)),
};

export function cleanState(value: unknown): Data {
  const known = { ...SETTINGS, ...FACTS };
  return isData(value) ? Object.fromEntries(Object.entries(value).filter(([key, v]) => known[key]?.(v))) : {};
}

export function cleanSettings(value: unknown): Data {
  return isData(value) ? Object.fromEntries(Object.entries(value).filter(([key, v]) => SETTINGS[key]?.(v))) : {};
}

/** What the eyes and the light do; never words, those are sealed. */
export function cleanLive(value: unknown): Data | undefined {
  if (!isData(value)) return undefined;
  const live: Data = {};
  if (Array.isArray(value.eyes) && value.eyes.length <= 3 && JSON.stringify(value.eyes).length < 400) live.eyes = value.eyes;
  if (value.light === 0 || value.light === 1) live.light = value.light;
  if (text(40)(value.doing)) live.doing = value.doing;
  return live;
}

const sealed: Check = (value) => typeof value === "string" && value.length < 3000 && /^[A-Za-z0-9+/=]+$/.test(value);
const nothing: Record<string, Check> = {};

/** What people can ask Yamper to do, and which fields go along. */
export const ACTIONS: Record<string, Record<string, Check>> = {
  ...Object.fromEntries(
    ["say", "ask", "forget", "learn", "personal", "timer", "wifi", "unwifi", "gptkey"].map((name) => [name, { x: sealed }]),
  ),
  report: { report: number(1, 1e9) },
  unreport: { report: number(1, 1e9) },
  voice: { v: text(40) },
  untimer: { timer: number(0, 1e9) },
  login: { back: text(300) },
  key: { code: text(500), state: text(100) },
  ...Object.fromEntries(["hello", "cheer", "hush", "find", "pet", "sleep", "wake", "undo", "wipe", "fresh", "restart", "update", "look", "gpt", "gptout"].map((name) => [name, nothing])),
};

/** The fields of an action, or null when it is not an action. */
export function cleanAction(message: Data): Data | null {
  const fields = Object.hasOwn(ACTIONS, String(message.do)) ? ACTIONS[String(message.do)] : undefined;
  if (!fields) return null;
  const clean: Data = { do: message.do };
  for (const [key, check] of Object.entries(fields)) {
    if (!check(message[key])) return null;
    clean[key] = message[key];
  }
  return clean;
}
