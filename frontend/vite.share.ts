/** Server-side share gate for the dev / preview server (owner request 2026-09-21: let a friend
 *  open the app through a temporary tunnel, no Tailscale install).
 *
 *  Anything that is not this PC or its LAN — a tunnel, a Tailscale peer, the internet — must
 *  first log in with `SHARE_PASSWORD` (an env var read when the server starts, **never in the
 *  bundle**, unlike the old client-side passcode whose hash ships in the JS and can be brute-forced
 *  offline). No `SHARE_PASSWORD` set ⇒ remote access is refused outright (fail closed). After
 *  login the read-only guard (`vite.guard.ts`) still applies: viewers can read, not change.
 *
 *  Local / LAN clients are untouched. Sessions live in memory (a restart logs everyone out). */

import { createHash, randomBytes, timingSafeEqual } from "node:crypto";
import type { IncomingMessage, ServerResponse } from "node:http";
import { apiAllowed, isRemote, normalizeAddr } from "./vite.guard";

const COOKIE = "an_session";
const SESSION_MS = 12 * 60 * 60 * 1000;

export function parseCookies(header: string | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const part of (header ?? "").split(";")) {
    const i = part.indexOf("=");
    if (i > 0) out[part.slice(0, i).trim()] = decodeURIComponent(part.slice(i + 1).trim());
  }
  return out;
}

/** Only same-site relative paths may be used as the post-login redirect. */
export function safeNext(next: string | undefined | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\") && !next.startsWith("/__auth") ? next : "/";
}

export function passwordMatches(input: string, expected: string): boolean {
  const a = createHash("sha256").update(input).digest();
  const b = createHash("sha256").update(expected).digest();
  return timingSafeEqual(a, b);
}

/** Fixed-window failure counter: `max` failures per `windowMs` per key locks that key. */
export class FailureLimiter {
  private hits = new Map<string, number[]>();
  constructor(private max: number, private windowMs: number, private now: () => number = Date.now) {}
  private recent(key: string): number[] {
    const t = this.now();
    const v = (this.hits.get(key) ?? []).filter((x) => t - x < this.windowMs);
    this.hits.set(key, v);
    return v;
  }
  /** Seconds until `key` may try again (0 = allowed now). */
  retryAfter(key: string): number {
    const v = this.recent(key);
    return v.length < this.max ? 0 : Math.ceil(((v[0] as number) + this.windowMs - this.now()) / 1000);
  }
  fail(key: string): void {
    this.recent(key).push(this.now());
  }
  clear(key: string): void {
    this.hits.delete(key);
  }
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function loginPage(next: string, error?: string): string {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Analytical — sign in</title>
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f8fafc;font:14px system-ui,sans-serif;color:#0f172a}
form{width:18rem;background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:1.5rem;box-shadow:0 1px 2px rgba(0,0,0,.04)}
h1{font-size:14px;margin:0 0 .25rem}p{font-size:12px;color:#64748b;margin:0 0 .75rem}
input{box-sizing:border-box;width:100%;padding:.4rem .5rem;border:1px solid #cbd5e1;border-radius:4px;font-size:14px}
button{margin-top:.75rem;width:100%;padding:.45rem;border:0;border-radius:4px;background:#0f172a;color:#fff;font-size:14px;cursor:pointer}
.e{color:#e11d48;font-size:12px;margin:.5rem 0 0}</style></head><body>
<form method="post" action="/__auth/login"><h1>Analytical</h1><p>Enter the access password you were given. View-only.</p>
<input type="hidden" name="next" value="${esc(next)}"><input type="password" name="password" autofocus autocomplete="current-password" placeholder="Password">
${error ? `<div class="e">${esc(error)}</div>` : ""}<button type="submit">Sign in</button></form></body></html>`;
}

function readForm(req: IncomingMessage, limit = 2048): Promise<URLSearchParams> {
  return new Promise((resolve) => {
    let body = "";
    req.on("data", (c: Buffer) => {
      if (body.length < limit) body += c.toString("utf8");
    });
    req.on("end", () => resolve(new URLSearchParams(body.slice(0, limit))));
    req.on("error", () => resolve(new URLSearchParams()));
  });
}

export interface ShareOptions {
  password?: string;
  allowWrite?: string[];
  log?: (msg: string) => void;
  now?: () => number;
}

type Next = (err?: unknown) => void;

export function shareMiddleware(opts: ShareOptions = {}) {
  const password = opts.password ?? "";
  const now = opts.now ?? Date.now;
  const log = opts.log ?? ((m: string) => console.log(`[share] ${m}`));
  const sessions = new Map<string, number>();
  const perClient = new FailureLimiter(5, 5 * 60_000, now);
  const overall = new FailureLimiter(30, 10 * 60_000, now);

  const clientKey = (req: IncomingMessage): string => {
    const xff = String(req.headers["cf-connecting-ip"] ?? req.headers["x-forwarded-for"] ?? "").split(",")[0]?.trim();
    return normalizeAddr(xff || req.socket.remoteAddress) || "unknown";
  };
  const valid = (req: IncomingMessage): boolean => {
    const tok = parseCookies(req.headers.cookie)[COOKIE];
    const exp = tok ? sessions.get(tok) : undefined;
    if (exp === undefined) return false;
    if (exp < now()) {
      sessions.delete(tok as string);
      return false;
    }
    return true;
  };
  const send = (res: ServerResponse, status: number, type: string, body: string, extra: Record<string, string> = {}) => {
    res.statusCode = status;
    res.setHeader("Content-Type", type);
    res.setHeader("Cache-Control", "no-store");
    for (const [k, v] of Object.entries(extra)) res.setHeader(k, v);
    res.end(body);
  };
  const problem = (res: ServerResponse, status: number, title: string, detail: string) =>
    send(res, status, "application/problem+json", JSON.stringify({ type: "about:blank", title, status, detail }));

  return async (req: IncomingMessage, res: ServerResponse, next: Next) => {
    const path = (req.url ?? "").split("?")[0] ?? "";
    const remote = isRemote(req.socket.remoteAddress, req.headers);

    if (!remote) return path.startsWith("/__auth/") ? send(res, 303, "text/plain", "", { Location: "/" }) : next();

    if (!password) return problem(res, 503, "Sharing is off", "Remote access is not enabled on this server.");

    if (path === "/__auth/logout") {
      const tok = parseCookies(req.headers.cookie)[COOKIE];
      if (tok) sessions.delete(tok);
      return send(res, 303, "text/plain", "", { Location: "/", "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax` });
    }

    if (path === "/__auth/login" && req.method === "POST") {
      const form = await readForm(req);
      const next_ = safeNext(form.get("next"));
      const key = clientKey(req);
      const wait = Math.max(perClient.retryAfter(key), overall.retryAfter("all"));
      if (wait > 0) return send(res, 429, "text/html; charset=utf-8", loginPage(next_, `Too many attempts — try again in ${wait}s.`), { "Retry-After": String(wait) });
      if (!passwordMatches(form.get("password") ?? "", password)) {
        perClient.fail(key);
        overall.fail("all");
        log(`login FAILED from ${key}`);
        return send(res, 401, "text/html; charset=utf-8", loginPage(next_, "Incorrect password."));
      }
      perClient.clear(key);
      const tok = randomBytes(24).toString("hex");
      sessions.set(tok, now() + SESSION_MS);
      log(`login ok from ${key}`);
      const secure = String(req.headers["x-forwarded-proto"] ?? "").includes("https") ? "; Secure" : "";
      return send(res, 303, "text/plain", "", {
        Location: next_,
        "Set-Cookie": `${COOKIE}=${tok}; Path=/; Max-Age=${SESSION_MS / 1000}; HttpOnly; SameSite=Lax${secure}`,
      });
    }

    if (!valid(req)) {
      if (path.startsWith("/api/")) return problem(res, 401, "Sign in required", "Open the site root and enter the access password.");
      const nextUrl = safeNext(req.method === "GET" ? req.url : "/");
      return send(res, 401, "text/html; charset=utf-8", loginPage(nextUrl));
    }

    if (
      !apiAllowed({ method: req.method, url: req.url, remoteAddress: req.socket.remoteAddress, headers: req.headers, allowWrite: opts.allowWrite })
    )
      return problem(res, 403, "Read-only", "This view is read-only — changes can only be made from the host PC.");
    return next();
  };
}
