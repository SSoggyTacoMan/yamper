import { env } from "cloudflare:workers";
import { expect, it, vi } from "vitest";
import { deliver } from "../src/auth";

it("sends through Resend with a scoped secret and keeps provider failures private", async () => {
  const message = { to: "new@example.com", subject: "Welcome", text: "123456", html: "<p>123456</p>" };
  const sender = { MAIL_FROM: env.MAIL_FROM, EMAIL: env.EMAIL, RESEND_API_KEY: "test-key" };
  const send = vi.fn().mockResolvedValueOnce(Response.json({ id: "sent" }))
    .mockResolvedValueOnce(new Response("private provider details", { status: 429 }));
  vi.stubGlobal("fetch", send);
  try {
    await deliver(sender, message);
    const [url, options] = send.mock.calls[0]!;
    expect(url).toBe("https://api.resend.com/emails");
    expect(options.headers.Authorization).toBe("Bearer test-key");
    expect(JSON.parse(options.body)).toEqual({ ...message, from: `Yamper <${env.MAIL_FROM}>` });
    await expect(deliver(sender, message)).rejects.toThrow("Mail provider refused delivery");
    expect(send).toHaveBeenCalledTimes(2);
  } finally {
    vi.unstubAllGlobals();
  }
});
