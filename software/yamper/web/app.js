"use strict";
const $ = (id) => document.getElementById(id);
const OTHER = "";
let chosen = null;

/** What Yamper's eyes do: look around, down, shut, wide open, search or be sad. */
const mood = (name) => ($("bot").dataset.mood = name);

function make(tag, text, name) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (name) element.className = name;
  return element;
}

function bars(signal) {
  const strong = signal > 66 ? 3 : signal > 33 ? 2 : 1;
  const all = make("div", "", "bars");
  all.setAttribute("role", "img");
  all.setAttribute("aria-label", ["Weak", "Good", "Strong"][strong - 1]);
  for (let n = 1; n <= 3; n++) all.append(make("i", "", n <= strong ? "on" : ""));
  return all;
}

function choose(network, button) {
  chosen = network;
  for (const other of $("networks").children) other.setAttribute("aria-checked", String(other === button));
  $("name").hidden = network.name !== OTHER;
  $("secret").hidden = !network.secured;
  $("connect").disabled = false;
}

function row(network) {
  const button = make("button", "", "row");
  button.type = "button";
  button.setAttribute("role", "radio");
  button.setAttribute("aria-checked", "false");
  button.append(make("span", network.name || "Another network"));
  if (network.name && !network.secured) button.append(make("em", "No password"));
  if (network.name) button.append(bars(network.signal));
  button.addEventListener("click", () => {
    if (chosen && chosen.name !== network.name) $("password").value = "";
    choose(network, button);
    const next = network.name === OTHER ? $("name") : network.secured ? $("password") : $("connect");
    next.focus();
    next.scrollIntoView({ block: "center", behavior: "smooth" });
  });
  return button;
}

function problem(text) {
  $("problem").textContent = text;
  $("problem").hidden = !text;
  $("text").hidden = Boolean(text);
  $("title").textContent = text ? "Hmm, that didn’t work" : "Which WiFi can I use?";
  if (text) mood("sad");
}

function draw(wifi) {
  $("site").textContent = wifi.site;
  problem(wifi.problem);
  const networks = [...wifi.networks, { name: OTHER, secured: true }];
  const rows = networks.map(row);
  $("networks").replaceChildren(...rows);
  const again = chosen ? networks.findIndex((network) => network.name === chosen.name) : -1;
  if (again >= 0) choose(networks[again], rows[again]);
}

async function ask(options) {
  const stop = new AbortController();
  const late = setTimeout(() => stop.abort(), 5000); // the network may be gone
  try {
    const answer = await fetch("/wifi", { ...options, signal: stop.signal });
    const result = await answer.json();
    if (!answer.ok) throw new Error(result.error);
    return result;
  } finally {
    clearTimeout(late);
  }
}

function show(name) {
  $("choose").hidden = name !== "choose";
  $("trying").hidden = name !== "trying";
  scrollTo(0, 0);
}

/** A mistake brings this network back. Then the page goes on by itself, with what was typed. */
async function follow() {
  const wifi = await ask().catch(() => null);
  if (!wifi || !wifi.problem) return setTimeout(follow, 2000);
  show("choose");
  draw(wifi);
  $("connect").disabled = false;
}

$("join").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!chosen) return;
  $("connect").disabled = true;
  problem("");
  document.activeElement.blur();
  mood("trying");
  try {
    await ask({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: chosen.name === OTHER ? $("name").value : chosen.name,
        password: chosen.secured ? $("password").value : "",
      }),
    });
    show("trying");
    setTimeout(follow, 2000);
  } catch (error) {
    const silent = error instanceof TypeError || error.name === "AbortError";
    problem(silent ? "I did not hear that. Try again." : error.message);
    $("connect").disabled = false;
  }
});

// Yamper does not look while someone types a password, unless it is shown.
const look = () => mood($("password").type === "text" ? "wide" : "shut");
$("password").addEventListener("focus", look);
$("name").addEventListener("focus", () => mood("down"));
for (const id of ["password", "name"]) $(id).addEventListener("blur", () => mood(""));
$("show").addEventListener("click", () => {
  const shown = $("password").type === "password";
  $("password").type = shown ? "text" : "password";
  $("show").textContent = shown ? "Hide" : "Show";
  $("show").setAttribute("aria-pressed", String(shown));
  $("password").focus();
  look();
});

ask()
  .then(draw)
  .catch(() => problem("I did not answer. Close this page and join “Yamper Setup” again."));
