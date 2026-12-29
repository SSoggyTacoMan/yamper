import { env } from "cloudflare:workers";
import { expect, it, vi } from "vitest";
import { deliver } from "../src/auth";
import { codeEmail } from "../src/mail";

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

it("builds a self-contained login code email with the contiguous code and escaped text", () => {
  const message = codeEmail("482913", "user@example.com", 10, "login@yamper.ssoggy.com");
  expect(message.to).toBe("user@example.com");
  expect(message.subject).toBe("482913 is your code for Yamper");
  expect(message.text).toContain("482913");
  expect(message.text).toContain("10 minutes");
  expect(message.html).toContain(">482913<");
  expect(message.html).toContain("yamper.ssoggy.com");
  expect(message.html).toContain("user@example.com");
  expect(message.html).not.toMatch(/(?:src|href|url)\s*[=(]\s*["']?https?:/i);

  const escaped = codeEmail("012345", 'a<b>@example.com', 5, "bad@<x>");
  expect(escaped.html).toContain("a&lt;b&gt;@example.com");
  expect(escaped.html).not.toContain("a<b>@example.com");
  expect(escaped.html).toContain(">Yamper</div>");
  expect(escaped.html).not.toContain("bad@");
  expect(escaped.html).not.toContain("<x>");
});
