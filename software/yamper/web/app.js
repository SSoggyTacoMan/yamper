"use strict";
const $ = (id) => document.getElementById(id);
const OTHER = "";
let chosen = null;

function row(name, note, secured) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "row";
  button.setAttribute("role", "radio");
  button.setAttribute("aria-checked", "false");
  for (const text of [name || "Another network", note]) {
    const span = document.createElement("span");
    span.textContent = text;
    button.append(span);
  }
  button.addEventListener("click", () => {
    chosen = { name, secured };
    for (const other of $("networks").children) other.setAttribute("aria-checked", String(other === button));
    $("name").hidden = name !== OTHER;
    $("secret").hidden = !secured;
    document.querySelector(".btn").disabled = false;
    (name === OTHER ? $("name") : secured ? $("password") : document.querySelector(".btn")).focus();
  });
  return button;
}

function problem(text) {
  $("problem").textContent = text;
  $("problem").hidden = !text;
}

async function load() {
  const answer = await fetch("/wifi");
  const wifi = await answer.json();
  $("site").textContent = wifi.site;
  problem(wifi.problem);
  const strength = (signal) => (signal > 66 ? "Strong" : signal > 33 ? "Good" : "Weak");
  $("networks").replaceChildren(
    ...wifi.networks.map((n) => row(n.name, strength(n.signal), n.secured)),
    row(OTHER, "", true),
  );
}

$("join").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!chosen) return;
  const button = document.querySelector(".btn");
  button.disabled = true;
  problem("");
  try {
    const answer = await fetch("/wifi", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: chosen.name === OTHER ? $("name").value : chosen.name,
        password: chosen.secured ? $("password").value : "",
      }),
    });
    const result = await answer.json();
    if (!answer.ok) throw new Error(result.error);
    $("choose").hidden = true;
    $("trying").hidden = false;
  } catch (error) {
    problem(error instanceof TypeError ? "Yamper did not answer. Try again." : error.message);
    button.disabled = false;
  }
});

load().catch(() => problem("Yamper did not answer. Close this page and join the network again."));
