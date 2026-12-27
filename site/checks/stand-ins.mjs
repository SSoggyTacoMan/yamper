// Stand-ins for OpenRouter, ChatGPT and Composio, for tests and for trying the site without accounts.
// They check what the real ones check: the secret of the login, and which tool is asked for.
import { createHash, createSign, generateKeyPairSync, randomUUID } from 'node:crypto';
import { createServer } from 'node:http';

const page = (title, link, text) => `<!doctype html><meta name="viewport" content="width=device-width"><title>${title}</title><body style="font:18px/1.5 system-ui;max-width:420px;margin:12vh auto;padding:0 20px"><h1>${title}</h1><p>${text}</p><p><a id="yes" href="${link}" style="display:inline-block;padding:12px 26px;border-radius:26px;background:#d2481a;color:#fff;text-decoration:none;font-weight:600">Allow</a></p>`;
const safe = s => String(s).replace(/[&<>"]/g, c => `&#${c.charCodeAt(0)};`);

export async function standIns(port = 0) {
  const codes = new Map(), accounts = new Map(), calls = [], money = { used: 0.41 };
  const answers = {
    GOOGLECALENDAR_EVENTS_LIST: { items: [{ summary: 'Swimming', start: { dateTime: '2026-12-28T15:00:00+01:00' }, end: { dateTime: '2026-12-28T16:00:00+01:00' } }] },
    TODOIST_GET_ALL_TASKS: { results: [{ content: 'Milk', due: { string: 'today' } }] },
  };
  const keys = generateKeyPairSync('rsa', { modulusLength: 2048 }), logins = new Map(), pack = v => Buffer.from(JSON.stringify(v)).toString('base64url');
  const signed = claims => { const text = `${pack({ alg: 'RS256', kid: 'stand-in' })}.${pack(claims)}`; return `${text}.${createSign('RSA-SHA256').update(text).sign(keys.privateKey, 'base64url')}`; };
  const server = createServer(async (request, response) => {
    const url = new URL(request.url, 'http://localhost'), chunks = []; for await (const chunk of request) chunks.push(chunk);
    const sent = Buffer.concat(chunks).toString(), data = /urlencoded/.test(request.headers['content-type']) ? Object.fromEntries(new URLSearchParams(sent)) : sent ? JSON.parse(sent) : {}, path = url.pathname, q = url.searchParams;
    const json = (value, status = 200) => { response.writeHead(status, { 'Content-Type': 'application/json' }); response.end(JSON.stringify(value)); }, html = text => { response.writeHead(200, { 'Content-Type': 'text/html' }); response.end(text); };
    calls.push({ method: request.method, path: path + url.search, data, key: request.headers['x-api-key'] || request.headers.authorization });
    // OpenRouter
    if (path === '/auth') {
      const code = randomUUID(), back = new URL(q.get('callback_url')); codes.set(code, q.get('code_challenge')); back.searchParams.set('code', code); back.searchParams.set('state', q.get('state'));
      return html(page('Not the real OpenRouter', safe(back.href), 'This is a stand-in for tests. Nothing is connected and nothing costs money.'));
    }
    if (path === '/api/v1/auth/keys') {
      const wanted = codes.get(data.code); codes.delete(data.code); const got = createHash('sha256').update(data.code_verifier || '').digest('base64url');
      return wanted && wanted === got ? json({ key: `sk-or-stand-in-${randomUUID()}` }) : json({ error: 'wrong code' }, 403);
    }
    if (path === '/api/v1/key') return json({ data: { usage_monthly: money.used, usage_daily: 0.03 } });
    // ChatGPT. Like the real one it sends the browser to a page that is not there.
    if (path === '/api/accounts/authorize') {
      const code = randomUUID(), again = q.get('client_id') !== 'dynamic_agent_client', client = again ? q.get('client_id') : `oaiapp_${randomUUID()}`, back = new URL(q.get('redirect_uri')); logins.set(code, { client, challenge: q.get('code_challenge'), nonce: q.get('nonce'), scope: q.get('scope') });
      back.searchParams.set('code', code); back.searchParams.set('state', q.get('state')); if (!again) back.searchParams.set('client_id', client);
      return html(page('Not the real ChatGPT', safe(back.href), 'This is a stand-in for tests. After this, your browser cannot open the next page. Copy its address.'));
    }
    if (path === '/api/accounts/oauth/token') {
      const login = logins.get(data.code); logins.delete(data.code); if (!login || login.client !== data.client_id || login.challenge !== createHash('sha256').update(data.code_verifier || '').digest('base64url')) return json({ error: 'invalid_grant' }, 400);
      const iss = `http://localhost:${server.address().port}`; return json({ access_token: `at-stand-in-${randomUUID()}`, refresh_token: `rt-stand-in-${randomUUID()}`, expires_in: 3600, scope: login.scope, id_token: signed({ iss, aud: login.client, sub: 'user-1', nonce: login.nonce, exp: Date.now() / 1000 + 3600 }) });
    }
    if (path === '/api/accounts/oauth/revoke') { response.writeHead(200); return response.end(); }
    if (path === '/.well-known/jwks.json') return json({ keys: [{ ...keys.publicKey.export({ format: 'jwk' }), kid: 'stand-in', alg: 'RS256', use: 'sig' }] });
    if (path === '/v1/models') return json({ models: [['gpt-one', 'GPT One', 'list'], ['gpt-two', 'GPT Two', 'list'], ['gpt-old', 'Old', 'hide']].map(([slug, display_name, visibility]) => ({ slug, display_name, visibility })) });
    // Composio
    if (path === '/api/v3.1/connected_accounts/link') {
      const id = `ca_${randomUUID()}`, app = data.auth_config_id.replace('stand_in_', ''); accounts.set(id, { id, app, user: data.user_id, status: 'INITIATED', back: data.callback_url });
      return json({ redirect_url: `http://localhost:${server.address().port}/link/${id}`, connected_account_id: id }, 201);
    }
    if (path.startsWith('/link/')) {
      const account = accounts.get(path.slice(6)); if (q.has('yes')) { account.status = 'ACTIVE'; response.writeHead(302, { Location: account.back }); return response.end(); }
      return html(page(`Not the real ${safe(account.app)}`, `${path}?yes`, 'This is a stand-in for tests. No account is connected.'));
    }
    if (path === '/api/v3.1/connected_accounts') return json({ items: [...accounts.values()].filter(a => a.user === q.get('user_ids') && a.status === 'ACTIVE').map(a => ({ id: a.id, user_id: a.user, toolkit: { slug: a.app } })) });
    if (path.startsWith('/api/v3.1/connected_accounts/') && request.method === 'DELETE') { accounts.delete(path.split('/').pop()); return json({ success: true }); }
    if (path.startsWith('/api/v3.1/tools/execute/')) {
      const tool = path.split('/').pop(), account = accounts.get(data.connected_account_id); if (!account || account.user !== data.user_id) return json({ error: 'not yours' }, 403);
      return json({ successful: true, error: null, data: answers[tool] || {} });
    }
    json({ error: 'unknown' }, 404);
  });
  await new Promise(done => server.listen(port, 'localhost', done));
  return { url: `http://localhost:${server.address().port}`, calls, money, close: () => { server.closeAllConnections(); server.close(); } };
}
export const LOGINS = JSON.stringify(Object.fromEntries(['googlecalendar', 'todoist', 'notion', 'slack', 'gmail', 'googledrive', 'github', 'linear', 'spotify'].map(a => [a, `stand_in_${a}`])));
