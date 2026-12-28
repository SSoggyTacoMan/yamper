# The website

`yamper.ssoggy.com` shows your Yamper as it is right now, and changes it. It has been online since 27 December 2026; how that was done is under **Putting it online**.

## Try it on your own computer

```bash
cd site
npm ci
npm run try
```

Open the address it prints. It starts with the setup, like the first time; `npm run try -- --keep` goes on where you were. A simulated Yamper is connected, and so are stand-ins for OpenRouter, ChatGPT and the apps, so nothing real happens and nothing costs money. In the terminal you play the outside world: `:dial 3`, `:hold`, `:hear how are you`, `:wifi off`. `:setup` makes it start without WiFi, and `:state` shows the address of its WiFi page. Stop with Ctrl+C.

The first time, it needs the Python environment of `software` ([SOFTWARE.md](SOFTWARE.md)).

## A simulated Yamper that really talks

Double-click `Yamper.command` on a Mac, or:

```bash
cd site
npm run sim
```

A page opens with your Yamper. Its two screens show the pixels that the firmware draws, it hears you through the microphone of this computer and talks through its speaker, with the brain and the voice that you connected on the website. Hold Space to talk, turn the dial with the arrow keys or by scrolling, press it with Enter, and hold Enter for the menu. The button and the dial on the picture work too. Close the page to stop.

- It is a real Yamper for the website: the first time you connect it there like any other. `SITE=http://...` uses another website. What it remembers is in `site/.wrangler/live-sim`.
- **It uses your real account.** Every answer counts for your ChatGPT plan or your OpenRouter limit.
- The first time, macOS asks whether Terminal may use the microphone.
- The WiFi and the battery are still pretend, it does not hear "Hey Yamper", and it does not update itself.
- The page is only on this computer and only opens with the key of that start, because it can open the microphone.

## How it fits together

| Where | What |
|---|---|
| `site/sim` | The window of the simulated Yamper that really talks; never put online |
| `site/web` | The page: no framework, only three.js for the picture |
| `site/src/index.ts` | The front door: who is it, and to which household does it go |
| `site/src/family.ts` | What people do with their own household: its name, who is in it, joining another one |
| `site/src/household.ts` | One object for each household, with its Yampers and everyone who looks |
| `site/src/lobby.ts` | Where a new Yamper waits, until someone presses its dial or types its code |
| `site/src/apps.ts` | The list of what Yamper may do in apps |
| `software/yamper/link.py` | The other end, on Yamper |

- **One connection for each Yamper**, and Yamper opens it. A heartbeat every 90 seconds, and changes at most every ten minutes. Only while someone has the page open does it tell at once what it does.
- **Pairing with the dial.** The page asks whether a new Yamper waits on the same internet connection. If there is exactly one, its eyes ask for a press on the dial. After the press it shows one of four faces, and the person taps the same one. The press protects the Yamper of somebody else; the face protects the person, because a program that pretends to be a Yamper can press by itself but cannot change the eyes of the real one. There is one try. After a mistake, or when two households ask, only the code works.
- **The eyes are never sent.** Yamper says "listening", and the page draws that itself.
- **The site has the colour of your Yamper.** You choose the colours of the case and the dial when you set it up, and later under **Settings, Colours**. The picture, the background, the cards and the buttons follow the case. `web/colour.js` works out every shade, and a check measures that all text stays readable for 135 cases in light and dark mode.
- **A change counts when Yamper confirms it.** Until then the page shows that it waits, and the picture stays as it was. When Yamper is offline, the server keeps the last value of every setting and gives it when Yamper is back.
- **Both ends notice a dead connection.** The page asks for a sign of life every 20 seconds and connects again when there is none.
- **Without the website Yamper is fine.** It keeps talking, and the dial and its menu work.

## What the server knows, and what it does not

| On the server | Only on Yamper |
|---|---|
| Email addresses, households | What it remembers about you |
| Settings such as volume, name and colours | What you say or type, and what it answers |
| Battery, name of the WiFi, when a timer ends | The names of timers, and its research |
| The connections with apps | The OpenRouter key, the ChatGPT login and the WiFi password |

What is on the right side is sealed on Yamper for the browsers of your household, and the server passes it on without being able to open it. That protects against anyone who reads the server or its logs. It does not protect against someone who changes the code of the website itself, because that code runs in your browser.

What Yamper asks from an app, such as your calendar, passes through the server and through Composio. The server does not keep it and does not log it.

**Apps can only read, add an event or a to-do, and control the music.** The server has a list of fifteen things it can ask, and it writes the question itself. Sending, changing and deleting are not in that list, so also a mail with a clever instruction in it cannot make Yamper do that.

## Accounts and households

Anyone can make an account with an email address, and gets an empty household of their own. Without a Yamper there is nothing to do in it. It does not matter whether you built yours or got it from someone: the server cannot tell a real Yamper from a simulated one, because all the software is open.

- **Everyone manages their own household**, under **Settings, Household**: its name, who is in it, and which Yampers it has. The owner is the one who has been in it longest. When the owner leaves, the next person takes over.
- **You choose who joins, and they choose too.** The owner invites an address, and that person sees it after logging in. Nobody is moved without saying yes. The site sends no mail for an invitation, so it cannot be used to bother strangers.
- **Everyone pays for their own AI.** A Yamper thinks with the ChatGPT plan or the OpenRouter account that was connected to it. The one who runs the website pays for the website, the login mails and Composio, and nothing else.
- **The admin** sees all addresses, and can move someone or keep an address out. Removing someone does that at once, on every device.

What keeps it safe:

| Against | What |
|---|---|
| Programs that ask for codes | Turnstile on the login page. Without its secret the server sends no codes at all |
| Mail to many strangers | At most 70 codes a day to addresses without an account, 20 an hour from one connection and 5 an hour to one address |
| Guessing codes | 5 tries for a login code; 10 for a pairing code in ten minutes, and 30 from one connection |
| Filling the server | 10 Yampers and 20 people in a household, and 10 new Yampers waiting on one connection |
| Using the apps for something else | Only for a household with a Yamper, and at most 30 requests a minute |

## The brain and the voice

Hearing, thinking and speaking are three separate things:

| | With ChatGPT only | With OpenRouter |
|---|---|---|
| Hearing | Google's free speech recognition | the same; Whisper takes over when it fails |
| Thinking | your ChatGPT plan | the brain you pick |
| Speaking | Google's free voice | ElevenLabs v4 Turbo, a natural voice that you can choose |

You can connect both: ChatGPT thinks, and OpenRouter speaks. An answer of two sentences (150 characters) costs about 0.6 cents to say; the voice Heart (Kokoro) sounds flatter and costs a fortieth of that. Both count for the monthly limit, and after that Yamper goes on with Google's free voice. ElevenLabs also gets the feeling that the eyes show, so it can sound sad or laugh. The wake word is recognised on Yamper itself. Without internet a simple voice on Yamper explains what is wrong.

**ChatGPT Plus or Pro.** OpenAI [allows this](https://developers.openai.com/siwc/token-sharing-open-source) for open-source and personal apps that run on your own device, and it is a preview that can change. Yamper makes the login, and OpenAI sends your browser to `127.0.0.1`, a page that does not open because Yamper is another device. You paste the address of that page into the website. It holds a code that works once, it goes sealed to Yamper, and it is worthless without a secret that never leaves Yamper. When the limit of your plan is reached, Yamper says so and waits; it never moves to something that costs money by itself. You set how much Yamper may use at [chatgpt.com/settings/usage](https://chatgpt.com/settings/usage).

**Thinking.** Under **Connect** you choose how long Yamper may think:

| | Everyday | Extra smart | ChatGPT |
|---|---|---|---|
| Automatic | Haiku 5.5 thinks briefly, and hands a hard question to Sonnet 5.6 | Sonnet 5.6 thinks briefly, and longer about a hard question | your model thinks briefly, and longer about a hard question |
| Always quick | Haiku 5.5, briefly | Sonnet 5.6, briefly | briefly |
| Always thorough | Sonnet 5.6, longer | Sonnet 5.6, longer | longer |

With Automatic, the quick model decides by itself, so an easy question does not wait for anything extra. You can also ask for it: "think hard about this". Research always thinks longer, except with Always quick. Yamper never moves from ChatGPT or Free to something that costs money. A hard question to Sonnet costs about 2 cents, calculated and not measured, and stops at the monthly limit like everything else.

**Limits and what was used.** Under **Connect** you see what OpenRouter cost today and this month, and you can set the monthly limit to any amount from $0.50 to $1000. For ChatGPT you see how often Yamper used your plan, and whether a limit was reached. How much of the plan is left, or when it starts again, OpenAI [does not tell apps](https://github.com/openai/codex/issues/54219); that is only on their own page. You can also just ask: "what are my limits?" or "how much did you spend this month?". Yamper answers that without the model, so it works when a limit is reached too.

A Claude or Gemini subscription cannot be used this way: Anthropic and Google do not allow it in other apps.

## Searching the web

With ChatGPT as the brain, searching is part of your plan. Otherwise Yamper searches through [OpenRouter](https://openrouter.ai/docs/guides/features/server-tools/web-search), with the same login. It costs about a cent or less for a quick question and a few cents for research, and counts for the monthly limit. It does not work with the free brain, and you can turn it off under **Connect**. A website is read in a separate question that has no other tools, so a page with a clever instruction in it cannot reach your calendar.

## What it costs

Calculated, not measured, with the prices of 27 December 2026 and 40 questions a day:

| Brain | A month |
|---|---|
| Everyday | about $1: half of it for the model, the rest for the voice and some searches. With Automatic thinking, about 2 cents more for every hard question |
| Extra smart | about $10, nearly all for the model |
| Free | $0, with a daily limit and without searching |
| ChatGPT | nothing on top of your Plus or Pro; it counts for the limits of that plan |

A question is about 2,500 tokens, because the character, the tools and what Yamper knows go along every time. The real amount is under **Connect, This month**.

## Limits you should know

- **The monthly limit is guarded by Yamper**, not by OpenRouter: their login cannot set a limit that starts again every month. Yamper checks after every conversation, so one answer can go a few cents over it. For a hard wall, set a limit on the key at [openrouter.ai/settings/keys](https://openrouter.ai/settings/keys).
- When you give a Yamper away, the apps stay connected to your household. The Yamper itself can no longer reach them.

## Checks

```bash
npm run check           # types, and the server with everything it must refuse
npm run check:browser   # three simulated Yampers, two households, a Mac and a phone
```

The second one also puts pictures of every page in `site/test-results`.

Sometimes it says that the local runtime of Cloudflare crashed. That is the program that plays Cloudflare on your computer; it starts again, and the check goes on to see that the page and the Yampers find each other again.

## Putting it online

`yamper.ssoggy.com` is live (including `0002_everyone.sql`, Resend login codes from `login@yamper.ssoggy.com`, and Turnstile as of 28 December 2026), so changes to it follow maintenance rules. Spotify in step 6 is optional. Receiving a live login code (and confirming open/click tracking is disabled in Resend) and connecting an app are still untested. After an update with a new file in `site/migrations`, run the second command of step 2 again before you deploy.

If you are **self-hosting** on your own domain, replace the operator-specific values in `site/wrangler.jsonc` before deploying: `routes` (your domain), `d1_databases[0].database_id` (from step 2), `MAIL_FROM` (your verified sender, e.g. `login@yamper.example.com`), `TURNSTILE_SITEKEY` (from step 4), and `COMPOSIO_AUTH` (your own Composio auth config IDs, or `""` for apps you do not offer).

These are the steps from the start:

1. **Cloudflare.** Log in with `npx wrangler login`. Your domain (e.g. `ssoggy.com`) must be in that account, and `routes[0].pattern` in `site/wrangler.jsonc` should match the hostname you want to serve (e.g. `yamper.example.com`).
2. **Database.** `npx wrangler d1 create yamper`, and put the id in `d1_databases[0].database_id` in `site/wrangler.jsonc`. Then `npx wrangler d1 migrations apply yamper --remote`.
3. **Mail.** For public sign-up on Workers Free, verify your sender domain (e.g. `yamper.example.com`) in [Resend](https://resend.com/docs/dashboard/domains/introduction) and set `MAIL_FROM` in `site/wrangler.jsonc` to an address on it (the hosted site uses `login@yamper.ssoggy.com`). Add Resend's DKIM and SPF records at the exact names shown, check DMARC alignment and leave inbox MX records alone. Disable click and open tracking. Store a sending-only key scoped to this domain with `npx wrangler secret put RESEND_API_KEY`. Only the operator needs an account. Resend receives the recipient and code. Check retention settings and test inbox placement before opening sign-up. The [free plan](https://resend.com/pricing) allows 100 messages per day across all users. New addresses share a limit of 70 attempts per 24 hours. If the provider quota runs out, even returning users must wait.
   Without `RESEND_API_KEY`, the Worker falls back to Cloudflare Email Sending (`send_email` in `site/wrangler.jsonc`). Run `npx wrangler email sending enable <your-domain>` for that option. Workers Free only sends to verified recipients there; public delivery through Cloudflare requires Workers Paid.
4. **The bot check.** Make a widget for your hostname with `npx wrangler turnstile widget create yamper --domain <your-hostname> --mode managed`. Put its site key in `TURNSTILE_SITEKEY` in `site/wrangler.jsonc`, and its secret in `npx wrangler secret put TURNSTILE_SECRET`. Login fails closed without `TURNSTILE_SECRET` (and note the hostname check in `site/src/auth.ts` must match the widget domain).
5. **Secrets.** `npx wrangler secret put ADMIN_EMAIL` (the address you log in with) and `npx wrangler secret put COMPOSIO_API_KEY` (plus `RESEND_API_KEY` from step 3 and `TURNSTILE_SECRET` from step 4). Confirm with `npx wrangler secret list`.
6. **Apps.** In [Composio](https://platform.composio.dev), make an auth config for every app you want. Spotify needs your own app from the [Spotify dashboard](https://developer.spotify.com/dashboard), and Premium to play music; the others work with the login of Composio. Put their ids (`ac_…`) in `COMPOSIO_AUTH` in `site/wrangler.jsonc` (replace the hosted site's IDs with your own when self-hosting). An app without an id is not on the page.
7. **Go.** `npm run deploy`. Add a redirect rule in Cloudflare sending `http://<your-hostname>` to `https://`. Open the site, log in, and pair a Yamper.
