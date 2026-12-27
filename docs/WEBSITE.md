# The website

`yamper.ssoggy.com` shows your Yamper as it is right now, and changes it. It has been online since 27 December 2026, without connected apps for now; how that was done is under **Putting it online**.

## Try it on your own computer

```bash
cd site
npm ci
npm run try
```

Open the address it prints. It starts with the setup, like the first time; `npm run try -- --keep` goes on where you were. A simulated Yamper is connected, and so are stand-ins for OpenRouter and the apps, so nothing real happens and nothing costs money. In the terminal you play the outside world: `:dial 3`, `:hold`, `:hear how are you`, `:wifi off`. Stop with Ctrl+C.

The first time, it needs the Python environment of `software` ([SOFTWARE.md](SOFTWARE.md)).

## How it fits together

| Where | What |
|---|---|
| `site/web` | The page: no framework, only three.js for the picture |
| `site/src/index.ts` | The front door: who is it, and to which household does it go |
| `site/src/household.ts` | One object for each household, with its Yampers and everyone who looks |
| `site/src/lobby.ts` | Where a new Yamper waits, with a code on its eyes |
| `site/src/apps.ts` | The list of what Yamper may do in apps |
| `software/yamper/link.py` | The other end, on Yamper |

- **One connection for each Yamper**, and Yamper opens it. A heartbeat every 90 seconds, and changes at most every ten minutes. Only while someone has the page open does it tell at once what it does.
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
| The connections with apps | The OpenRouter key and the WiFi password |

What is on the right side is sealed on Yamper for the browsers of your household, and the server passes it on without being able to open it. That protects against anyone who reads the server or its logs. It does not protect against someone who changes the code of the website itself, because that code runs in your browser.

What Yamper asks from an app, such as your calendar, passes through the server and through Composio. The server does not keep it and does not log it.

**Apps can only read, add an event or a to-do, and control the music.** The server has a list of fifteen things it can ask, and it writes the question itself. Sending, changing and deleting are not in that list, so also a mail with a clever instruction in it cannot make Yamper do that.

## Searching the web

Yamper searches through [OpenRouter](https://openrouter.ai/docs/guides/features/server-tools/web-search), with the same login. It costs about a cent or less for a quick question and a few cents for research, and counts for the monthly limit. It does not work with the free brain, and you can turn it off under **Connect**. A website is read in a separate question that has no other tools, so a page with a clever instruction in it cannot reach your calendar.

## What it costs

Calculated, not measured, with the prices of 27 December 2026 and 40 questions a day:

| Brain | A month |
|---|---|
| Everyday | about $1: half of it for the model, the rest for the voice and some searches |
| Extra smart | about $10, nearly all for the model |
| Free | $0, with a daily limit and without searching |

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

The site is live, so changes to it follow the rules for maintenance. Steps 1 to 4 and 6 are done; the key for Composio is still a placeholder, so step 5 is open. These are the steps from the start:

1. **Cloudflare.** Log in with `npx wrangler login`. The domain `ssoggy.com` must be in that account.
2. **Database.** `npx wrangler d1 create yamper`, and put the id in `site/wrangler.jsonc`. Then `npx wrangler d1 migrations apply yamper --remote`.
3. **Mail.** `npx wrangler email sending enable yamper.ssoggy.com`, and wait until it is verified. On the free plan of Cloudflare, mail only goes to addresses that are verified in your account under Email Routing, so add someone there before you let them in. Mail to any other address needs Workers Paid.
4. **Secrets.** `npx wrangler secret put ADMIN_EMAIL` (the address you log in with) and `npx wrangler secret put COMPOSIO_API_KEY`.
5. **Apps.** In [Composio](https://platform.composio.dev), make an auth config for every app you want. Spotify needs your own app from the [Spotify dashboard](https://developer.spotify.com/dashboard), and Premium to play music; the others work with the login of Composio. Put their ids (`ac_…`) in `COMPOSIO_AUTH` in `site/wrangler.jsonc`. An app without an id is not on the page.
6. **Go.** `npm run deploy`. A redirect rule in Cloudflare sends `http://yamper.ssoggy.com` to `https://`. Open the site, log in, and pair a Yamper.
