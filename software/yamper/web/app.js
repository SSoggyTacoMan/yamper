"use strict";

const $ = (id) => document.getElementById(id);

// Everything on the page is made with this. Text is always text and never HTML,
// because network names and memories can contain anything.
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value != null) node.setAttribute(name, value);
  }
  node.append(...children.filter((child) => child != null));
  return node;
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 5000);
}

async function api(path, data) {
  const options = data === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Yamper does not answer. Is it on, and are you on the same WiFi?");
  }
  if (response.status === 401) {
    location.reload();
    return new Promise(() => {});
  }
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error || "Something went wrong.");
  return answer;
}

// Run something for a button: it is off while busy, and problems are always shown.
async function run(button, work) {
  if (button) button.disabled = true;
  try {
    const answer = await work();
    if (answer && answer.message) toast(answer.message);
    return answer;
  } catch (problem) {
    toast(problem.message);
    return null;
  } finally {
    if (button) button.disabled = false;
  }
}

function onSubmit(id, work) {
  $(id).addEventListener("submit", (event) => {
    event.preventDefault();
    run(event.submitter, work);
  });
}

function onClick(id, work) {
  $(id).addEventListener("click", (event) => run(event.currentTarget, work));
}

function duration(seconds) {
  const minutes = Math.floor(seconds / 60);
  if (seconds < 60) return `${Math.round(seconds)} s`;
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 2880) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return `${Math.floor(minutes / 1440)} days`;
}

// --- Home ---

const NETWORK_STATES = {
  starting: "Connecting…", online: "Online", offline: "No internet",
  setup: "Setup hotspot is open", connecting: "Connecting…",
};

async function loadStatus() {
  let status;
  try {
    status = await api("/api/status");
  } catch (problem) {
    $("summary").textContent = problem.message;
    return;
  }
  document.title = status.robot_name;
  $("name").textContent = status.robot_name;
  $("summary").textContent = status.asleep ? "Asleep. Press the button to wake me."
    : `Feeling ${status.mood}, awake for ${duration(status.uptime_seconds)}.`;

  const battery = status.battery;
  const trend = status.battery_per_hour;
  const facts = [
    ["Battery", battery ? `${battery.percent}%${battery.charging ? ", charging" : ""}` : "Not found"],
    ["WiFi", status.wifi_name || NETWORK_STATES[status.wifi_state] || "Unknown"],
  ];
  if (battery && !battery.charging && trend < -0.5) {
    facts.push(["Battery left", `about ${duration((battery.percent / -trend) * 3600)}`]);
  }
  if (status.wake_word) facts.push(["Wake word", status.wake_word]);
  facts.push(["Conversations", String(status.conversations)]);
  if (status.resources.temperature != null) {
    facts.push(["Temperature", `${Math.round(status.resources.temperature)} °C`]);
  }
  if (status.resources.memory_free_mb != null) {
    facts.push(["Free memory", `${status.resources.memory_free_mb} MB`]);
  }
  $("facts").replaceChildren(
    ...facts.map(([name, value]) => el("div", {}, el("dt", {}, name), el("dd", {}, value))),
  );

  const notices = [];
  if (status.needs_key) {
    notices.push(el("p", { class: "notice" }, "I can't chat yet. ",
      el("a", { href: "#brain" }, "Add an API key")));
  }
  if (status.wifi_state === "setup" && status.hotspot_open) {
    notices.push(el("p", { class: "notice" },
      "This hotspot has no password. Someone nearby could read the WiFi password you type."));
  }
  $("notices").replaceChildren(...notices);

  $("timers").replaceChildren(...(status.timers.length ? status.timers.map((timer) =>
    el("li", {},
      `${timer.label || timer.kind} in ${duration(timer.remaining)}`,
      el("button", { class: "quiet", onclick: (event) => run(event.currentTarget, async () => {
        await api("/api/timers/cancel", { id: timer.id });
        await loadStatus();
      }) }, "Cancel")))
    : [el("li", {}, "None. Say “set a timer for five minutes”.")]));
}

function watchEyes() {
  const image = $("eyes");
  const next = () => {
    if (document.hidden) return setTimeout(next, 1000);
    image.src = `/api/eyes.png?${Date.now()}`;
  };
  image.addEventListener("load", () => setTimeout(next, 400));
  image.addEventListener("error", () => setTimeout(next, 4000));
  next();
}

for (const button of document.querySelectorAll("[data-test]")) {
  button.addEventListener("click", () => {
    if (button.dataset.test === "button") toast("Press the button on Yamper now.");
    run(button, () => api("/api/test", { what: button.dataset.test }));
  });
}
onSubmit("say", () => api("/api/test", { what: "voice", text: $("say-text").value }));

// --- WiFi ---

async function loadWifi() {
  const wifi = await api("/api/wifi");
  const name = wifi.name ? ` (${wifi.name})` : "";
  $("wifi-state").textContent = wifi.problem || `${NETWORK_STATES[wifi.state] || ""}${name}`;
  $("networks").replaceChildren(...wifi.networks.map((network) =>
    el("li", {},
      `${network.name}${network.secured ? "" : " (open)"}, ${network.signal}%`,
      el("button", { class: "quiet", type: "button", onclick: () => {
        $("ssid").value = network.name;
        $("wifi-password").focus();
      } }, "Choose"))));
  $("hotspot-hint").textContent =
    `Without WiFi, Yamper opens its own network called “${wifi.setup_ap}”` +
    (wifi.hotspot_password ? ", with the password from your setup."
      : ". It has no password; set WIFI_SETUP_AP_PASSWORD to protect it.");
}

onClick("scan", async () => {
  await api("/api/wifi/scan", {});
  await new Promise((done) => setTimeout(done, 5000));
  await loadWifi();
});
onSubmit("join", () =>
  api("/api/wifi/connect", { ssid: $("ssid").value, password: $("wifi-password").value }));

// --- AI services ---

const KEY_LINKS = {
  HACKCLUB_API_KEY: ["Hack Club key", "https://ai.hackclub.com/dashboard"],
  OPENROUTER_API_KEY: ["OpenRouter key", "https://openrouter.ai/keys"],
  OPENAI_API_KEY: ["OpenAI key", "https://platform.openai.com/api-keys"],
};

async function loadServices() {
  const services = await api("/api/services");
  const select = (name, label, choices) => [
    el("label", { for: name }, label),
    el("select", { id: name, name }, ...choices.map((choice) =>
      el("option", { value: choice, selected: choice === services[name] },
        services.labels[choice] || choice))),
  ];
  const keys = Object.entries(KEY_LINKS).flatMap(([name, [label, link]]) => [
    el("label", { for: name }, label),
    el("input", {
      id: name, name, type: "password", autocomplete: "off",
      placeholder: services.keys[name] ? "Saved. Type to replace it." : "Not set",
    }),
    el("p", { class: "hint" }, "Get one at ",
      el("a", { href: link, target: "_blank", rel: "noreferrer" }, new URL(link).host)),
  ]);
  $("services").replaceChildren(
    ...select("LLM_PROVIDER", "Thinking", services.llm_choices),
    ...select("STT_PROVIDER", "Understanding speech", services.audio_choices),
    ...select("TTS_PROVIDER", "Speaking", services.audio_choices),
    ...keys,
    el("button", {}, "Save and restart"),
  );
}

onSubmit("services", () => {
  const changes = {};
  for (const field of $("services").elements) {
    if (field.name && (field.value || field.tagName === "SELECT")) changes[field.name] = field.value;
  }
  return api("/api/services", changes);
});
onClick("test-ai", () => api("/api/test", { what: "ai" }));

// --- Settings ---

function settingField(item, value) {
  const id = `setting-${item.name}`;
  const hint = item.help ? el("p", { class: "hint", id: `${id}-hint` }, item.help) : null;
  const common = { id, name: item.name, "aria-describedby": item.help ? `${id}-hint` : null };
  if (item.kind === "bool") {
    return [el("div", { class: "check" },
      el("input", { ...common, type: "checkbox", checked: value }),
      el("label", { for: id }, item.label)), hint];
  }
  if (item.choices) {
    return [el("label", { for: id }, item.label),
      el("select", common, ...item.choices.map((choice) =>
        el("option", { value: choice, selected: choice === value }, choice))), hint];
  }
  if (item.kind === "int" && item.maximum === 100) {
    const shown = el("span", {}, `${value}%`);
    return [el("label", { for: id }, `${item.label}: `, shown),
      el("input", { ...common, type: "range", min: item.minimum, max: 100, value,
        oninput: (event) => { shown.textContent = `${event.target.value}%`; } }), hint];
  }
  const number = item.kind !== "str";
  return [el("label", { for: id }, item.label),
    el("input", { ...common, type: number ? "number" : "text", value,
      min: number ? item.minimum : null, max: number ? item.maximum : null,
      step: item.kind === "float" ? "any" : null }), hint];
}

let definitions = {};
async function loadSettings() {
  const answer = await api("/api/settings");
  definitions = answer.definitions;
  const groups = new Map();
  for (const item of Object.values(definitions)) {
    if (!groups.has(item.group)) groups.set(item.group, el("fieldset", {}, el("legend", {}, item.group)));
    groups.get(item.group).append(
      ...settingField(item, answer.settings[item.name]).filter((node) => node));
  }
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const field = groups.get("You") && groups.get("You").querySelector("[name=timezone]");
  if (field && !field.value && zone) field.placeholder = zone;
  $("setting-fields").replaceChildren(...groups.values(), el("button", {}, "Save settings"));
}

onSubmit("setting-fields", async () => {
  const changes = {};
  for (const field of $("setting-fields").elements) {
    const item = definitions[field.name];
    if (!item) continue;
    if (item.kind === "bool") changes[field.name] = field.checked;
    else changes[field.name] = item.kind === "str" ? field.value : Number(field.value);
  }
  const answer = await api("/api/settings", { changes });
  return { message: Object.keys(answer.changed).length ? "Saved." : "Nothing was changed." };
});

// --- Memory ---

function showMemories(facts) {
  $("memories").replaceChildren(...(facts.length ? facts.map((fact) =>
    el("li", {}, fact, el("button", { class: "quiet", onclick: (event) =>
      run(event.currentTarget, async () => {
        showMemories((await api("/api/memory/forget", { scope: "exact", text: fact })).facts);
      }) }, "Forget")))
    : [el("li", {}, "Nothing yet. Say “remember that my cat is called Tom”.")]));
}
async function loadMemory() {
  showMemories((await api("/api/memory")).facts);
}
onSubmit("remember", async () => {
  const answer = await api("/api/memory/remember", { text: $("remember-text").value });
  $("remember-text").value = "";
  showMemories(answer.facts);
  return { message: answer.added ? "I'll remember that." : "I already knew that." };
});
onClick("forget-all", async () => {
  if (!confirm("Forget your name, all memories, reminders and the current conversation?")) return null;
  showMemories((await api("/api/memory/forget", { scope: "all" })).facts);
  return { message: "Everything is forgotten." };
});

// --- Care ---

async function loadCare() {
  const [update, health] = await Promise.all([api("/api/update"), api("/api/diagnostics")]);
  $("version").textContent = `Version ${update.version}${update.commit ? ` (${update.commit})` : ""}. ` +
    (update.undone ? `Update ${update.undone} kept crashing and was undone. ` : "") +
    (update.message || "");
  $("checks").replaceChildren(...health.checks.map((check) =>
    el("li", { class: check.status }, `${check.name}: ${check.detail}`)));
}
onClick("check-update", async () => {
  const answer = await api("/api/update/check", {});
  if (answer.error) throw new Error(answer.error);
  $("changes").replaceChildren(...answer.changes.map((change) => el("li", {}, change)));
  $("install-update").hidden = !answer.available;
  return { message: answer.available ? "There is an update." : "Yamper is up to date." };
});
onClick("install-update", async () => {
  if (!confirm("Update now? Yamper is away for a few minutes.")) return null;
  return api("/api/update/install", { confirm: "UPDATE" });
});
onClick("clear-errors", () => api("/api/diagnostics/clear", {}));
onClick("reset", async () => {
  if (prompt("This cannot be undone. Type RESET to erase everything.") !== "RESET") return null;
  return api("/api/factory-reset", { confirm: "RESET" });
});
onClick("lock", async () => {
  await fetch("/logout", { method: "POST" });
  location.reload();
});

// --- Sections ---

const LOADERS = {
  home: loadStatus, wifi: loadWifi, brain: loadServices,
  settings: loadSettings, memory: loadMemory, care: loadCare,
};
function openSection() {
  const name = location.hash.slice(1) in LOADERS ? location.hash.slice(1) : "home";
  for (const section of document.querySelectorAll("main > section")) {
    section.classList.toggle("open", section.id === name);
  }
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${name}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
  run(null, LOADERS[name]);
}
window.addEventListener("hashchange", openSection);
setInterval(() => { if (!document.hidden) loadStatus(); }, 5000);
openSection();
loadStatus();
watchEyes();
