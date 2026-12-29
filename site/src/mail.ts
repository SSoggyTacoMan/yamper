/** The login code email, dressed up like Yamper itself. */

const ESCAPED: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

const escapeHtml = (value: string) => value.replace(/[&<>"']/g, (char) => ESCAPED[char]!);

function hostOf(from?: string): string {
  const match = /@([a-z0-9.-]+\.[a-z]{2,})$/i.exec((from ?? "").trim());
  return match ? match[1]!.toLowerCase() : "";
}

function eyeCell(): string {
  return `<td class="y-eye" width="32" height="20" align="center" valign="middle" bgcolor="#050507" style="width:32px;height:20px;background-color:#050507;border:2px solid #c94616;border-radius:6px;font-size:0;line-height:0;box-shadow:inset 0 1px 0 rgba(255,255,255,0.08);">
    <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;">
      <tr>
        <td width="13" height="13" align="center" valign="middle" bgcolor="#ffffff" style="width:13px;height:13px;background-color:#ffffff;border-radius:999px;font-size:0;line-height:0;">
          <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;">
            <tr>
              <td width="6" height="6" align="left" valign="top" bgcolor="#050507" style="width:6px;height:6px;background-color:#050507;border-radius:999px;font-size:0;line-height:0;padding:1px 0 0 1px;">
                <div style="width:2px;height:2px;background-color:#ffffff;border-radius:999px;font-size:0;line-height:0;">&nbsp;</div>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </td>`;
}

function yamperHead(): string {
  const slot = (height: number) =>
    `<td width="2" valign="top" style="width:2px;font-size:0;line-height:0;"><div style="width:2px;height:${height}px;background-color:#7a2a0d;border-radius:2px;font-size:0;line-height:0;">&nbsp;</div></td>`;
  const gap = `<td width="4" style="width:4px;font-size:0;line-height:0;">&nbsp;</td>`;
  const micDot = `<div style="width:2px;height:2px;background-color:#7a2a0d;border-radius:999px;margin-bottom:2px;font-size:0;line-height:0;">&nbsp;</div>`;

  return `<table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="border-collapse:collapse;margin:0 auto;">
    <tr>
      <td align="center" style="font-size:0;line-height:0;padding:0;">
        <table role="presentation" width="104" cellpadding="0" cellspacing="0" border="0" style="width:104px;border-collapse:collapse;">
          <tr>
            <td width="26" style="width:26px;font-size:0;line-height:0;">&nbsp;</td>
            <td width="24" valign="bottom" style="width:24px;font-size:0;line-height:0;">
              <div style="width:24px;height:5px;background-color:#c9d1d4;border-radius:3px 3px 0 0;font-size:0;line-height:0;">&nbsp;</div>
            </td>
            <td width="15" style="width:15px;font-size:0;line-height:0;">&nbsp;</td>
            <td width="16" valign="bottom" style="width:16px;font-size:0;line-height:0;">
              <table role="presentation" width="16" cellpadding="0" cellspacing="0" border="0" style="width:16px;border-collapse:collapse;background-color:#f6ead2;border-radius:3px 3px 0 0;">
                <tr>
                  <td width="3" height="8" style="width:3px;height:8px;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="1" bgcolor="#e0d0b4" style="width:1px;background-color:#e0d0b4;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="3" style="width:3px;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="1" bgcolor="#e0d0b4" style="width:1px;background-color:#e0d0b4;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="4" style="width:4px;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="1" bgcolor="#e0d0b4" style="width:1px;background-color:#e0d0b4;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="3" style="width:3px;font-size:0;line-height:0;">&nbsp;</td>
                </tr>
              </table>
            </td>
            <td width="23" style="width:23px;font-size:0;line-height:0;">&nbsp;</td>
          </tr>
        </table>
      </td>
    </tr>
    <tr>
      <td align="center" style="font-size:0;line-height:0;padding:0;">
        <table role="presentation" width="104" height="94" cellpadding="0" cellspacing="0" border="0" bgcolor="#ec5a22" class="y-head" style="width:104px;height:94px;border-collapse:separate;background-color:#ec5a22;border-radius:22px;box-shadow:0 4px 0 #c94616,0 14px 28px rgba(12,52,64,0.22);">
          <tr>
            <td height="22" style="height:22px;font-size:0;line-height:0;">&nbsp;</td>
          </tr>
          <tr>
            <td align="center" valign="middle" style="font-size:0;line-height:0;padding:0;">
              <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="border-collapse:separate;margin:0 auto;">
                <tr>
                  ${eyeCell()}
                  <td width="8" style="width:8px;font-size:0;line-height:0;">&nbsp;</td>
                  ${eyeCell()}
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td height="14" style="height:14px;font-size:0;line-height:0;">&nbsp;</td>
          </tr>
          <tr>
            <td valign="top" style="font-size:0;line-height:0;padding:0;">
              <table role="presentation" width="104" cellpadding="0" cellspacing="0" border="0" style="width:104px;border-collapse:collapse;">
                <tr>
                  <td width="16" style="width:16px;font-size:0;line-height:0;">&nbsp;</td>
                  <td width="2" valign="top" style="width:2px;font-size:0;line-height:0;padding-top:1px;">
                    ${micDot}${micDot}<div style="width:2px;height:2px;background-color:#7a2a0d;border-radius:999px;font-size:0;line-height:0;">&nbsp;</div>
                  </td>
                  <td width="15" style="width:15px;font-size:0;line-height:0;">&nbsp;</td>
                  ${slot(8)}${gap}${slot(12)}${gap}${slot(15)}${gap}${slot(16)}${gap}${slot(15)}${gap}${slot(12)}${gap}${slot(8)}
                  <td width="33" style="width:33px;font-size:0;line-height:0;">&nbsp;</td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td height="18" style="height:18px;font-size:0;line-height:0;">&nbsp;</td>
          </tr>
        </table>
      </td>
    </tr>
  </table>`;
}

export function codeEmail(
  code: string,
  email: string,
  minutes: number,
  from?: string,
): { to: string; subject: string; text: string; html: string } {
  const safeCode = escapeHtml(code);
  const safeEmail = escapeHtml(email);
  const host = hostOf(from);
  const safeHost = escapeHtml(host);
  const preheader = `It works once, for ${minutes} minutes. Didn’t ask for it? You can ignore this mail.`;
  const padding = "&#847;&zwnj;&nbsp;".repeat(28);
  const text = [
    `Your code for Yamper is ${code}.`,
    "",
    `It works once, for ${minutes} minutes.`,
    "Didn’t ask for it? You can ignore this mail. Nobody gets in without the code.",
  ].join("\n");

  const html = `<!doctype html>
<html lang="en" xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<meta name="format-detection" content="telephone=no,date=no,address=no,email=no">
<title>${safeCode} is your code for Yamper</title>
<style>
  :root { color-scheme: light dark; supported-color-schemes: light dark; }
  body, table, td { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
  a[x-apple-data-detectors], #MessageViewBody a, u + #body a { color: inherit !important; text-decoration: none !important; font-size: inherit !important; font-family: inherit !important; font-weight: inherit !important; line-height: inherit !important; }
  @media (max-width: 480px) {
    .y-wrap { padding: 30px 14px 36px !important; }
    .y-card { padding: 28px 20px 24px !important; border-radius: 24px !important; }
    .y-title { font-size: 27px !important; }
    .y-screen { padding: 20px 12px !important; }
    .y-code { font-size: 32px !important; letter-spacing: 0.2em !important; padding-left: 0.2em !important; }
  }
  @media (prefers-color-scheme: dark) {
    .y-bg { background-color: #155363 !important; }
    .y-tail { border-bottom-color: #182326 !important; }
    .y-card { background-color: #182326 !important; box-shadow: 0 18px 46px rgba(0, 0, 0, 0.36) !important; }
    .y-head { box-shadow: 0 4px 0 #b83f12, 0 16px 32px rgba(0, 0, 0, 0.34) !important; }
    .y-eyebrow { color: #f0703c !important; }
    .y-title { color: #edf5f7 !important; }
    .y-sub { color: #9bb0b7 !important; }
    .y-bezel { background-color: #243338 !important; }
    .y-meta { color: #9bb0b7 !important; }
    .y-dot { background-color: #f0703c !important; }
    .y-rule { border-top-color: #293b40 !important; }
    .y-note { color: #9bb0b7 !important; }
    .y-foot { color: #d6eef5 !important; }
    .y-foot-soft { color: #a7cfd9 !important; }
  }
</style>
</head>
<body id="body" class="y-bg" style="margin:0;padding:0;background-color:#a9dcea;-webkit-font-smoothing:antialiased;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all;font-size:1px;line-height:1px;color:#a9dcea;">${escapeHtml(preheader)}${padding}</div>
  <table role="presentation" class="y-bg" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#a9dcea" style="width:100%;border-collapse:collapse;background-color:#a9dcea;">
    <tr>
      <td class="y-wrap" align="center" valign="top" style="padding:46px 16px 48px;">
        <!--[if mso]><table role="presentation" width="460" align="center" cellpadding="0" cellspacing="0" border="0"><tr><td><![endif]-->
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:460px;border-collapse:collapse;">
          <tr>
            <td align="center" style="padding:0 0 18px;">
              ${yamperHead()}
            </td>
          </tr>
          <tr>
            <td align="center" style="font-size:0;line-height:0;padding:0;">
              <div class="y-tail" style="width:0;height:0;border-left:13px solid transparent;border-right:13px solid transparent;border-bottom:12px solid #ffffff;margin:0 auto;font-size:0;line-height:0;">&nbsp;</div>
            </td>
          </tr>
          <tr>
            <td class="y-card" align="center" bgcolor="#ffffff" style="background-color:#ffffff;border-radius:28px;padding:34px 32px 28px;box-shadow:0 16px 42px rgba(12,52,64,0.14);text-align:center;">
              <p class="y-eyebrow" style="margin:0 0 10px;font-size:12px;line-height:1;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:#d2481a;">Yamper &middot; One-time code</p>
              <h1 class="y-title" style="margin:0 0 10px;font-size:31px;line-height:1.12;font-weight:700;letter-spacing:-0.025em;color:#10252c;">Here&rsquo;s your code</h1>
              <p class="y-sub" style="margin:0 0 24px;font-size:16px;line-height:1.45;color:#54696f;">Type these six numbers to log in. <span style="white-space:nowrap;">No passwords here.</span></p>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:separate;margin:0 0 18px;">
                <tr>
                  <td class="y-bezel" align="center" bgcolor="#e7eff2" style="background-color:#e7eff2;border-radius:21px;padding:5px;">
                    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:separate;">
                      <tr>
                        <td class="y-screen" align="center" bgcolor="#050507" style="background-color:#050507;border-radius:16px;padding:22px 16px;box-shadow:inset 0 1px 0 rgba(255,255,255,0.09);">
                          <span class="y-code" style="display:inline-block;font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,'Liberation Mono','Courier New',monospace;font-size:40px;line-height:1.1;font-weight:700;letter-spacing:0.24em;padding-left:0.24em;color:#ffffff;font-variant-numeric:tabular-nums;white-space:nowrap;text-decoration:none;">${safeCode}</span>
                        </td>
                      </tr>
                    </table>
                  </td>
                </tr>
              </table>
              <table role="presentation" cellpadding="0" cellspacing="0" border="0" align="center" style="border-collapse:collapse;margin:0 auto 24px;">
                <tr>
                  <td valign="middle" style="padding-right:7px;font-size:0;line-height:0;">
                    <div class="y-dot" style="width:7px;height:7px;background-color:#ec5a22;border-radius:999px;font-size:0;line-height:0;">&nbsp;</div>
                  </td>
                  <td class="y-meta" valign="middle" style="font-size:14px;line-height:1.4;font-weight:500;color:#54696f;">Works once &middot; expires in ${minutes} minutes</td>
                </tr>
              </table>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;">
                <tr>
                  <td class="y-rule" style="border-top:1px solid #e3ecef;padding-top:18px;font-size:14px;line-height:1.5;text-align:center;">
                    <span class="y-note" style="color:#54696f;">Didn&rsquo;t ask for this? You can ignore this mail.<br>Nobody gets in without the code.</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td align="center" style="padding:20px 12px 0;font-size:13px;line-height:1.55;text-align:center;">
              <div class="y-foot" style="color:#0c3440;font-weight:600;">Yamper${safeHost ? ` &middot; <span style="font-weight:500;">${safeHost}</span>` : ""}</div>
              <div class="y-foot-soft" style="color:#255563;font-size:12px;">Sent to ${safeEmail}</div>
            </td>
          </tr>
        </table>
        <!--[if mso]></td></tr></table><![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>`;

  return {
    to: email,
    subject: `${code} is your code for Yamper`,
    text,
    html,
  };
}
