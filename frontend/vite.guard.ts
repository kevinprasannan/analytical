/** Read-only guard for the dev server's `/api` proxy (owner request 2026-09-21: let a
 *  friend view the app over Tailscale without being able to change anything).
 *
 *  The API has no auth and its write endpoints (config, instrument add/delete, runs) are
 *  unprotected, so a shared viewer must not reach them. Requests that come from this PC or
 *  its own LAN keep full access; anything else — Tailscale peers (100.64.0.0/10, fd7a::/48),
 *  the public internet — may only read. Also treated as *not* local: any request carrying
 *  `X-Forwarded-For` / `Tailscale-User-Login`, because `tailscale serve` / Funnel forward
 *  from 127.0.0.1 and would otherwise look like the owner.
 *
 *  Pure so it can be unit-tested; wired into `vite.config.ts`. */

const READ_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

/** POSTs that only *compute* (no state change) and so are fine for a viewer. */
const READ_ONLY_POSTS = [/^\/api\/v1\/instruments\/\d+\/option-strategies\/payoff\/?$/];

export function normalizeAddr(addr: string | undefined | null): string {
  return (addr ?? "").replace(/^::ffff:/i, "").toLowerCase();
}

/** Loopback or a private LAN address (RFC 1918). Tailscale's 100.64.0.0/10 is NOT one. */
export function isLocalAddr(addr: string | undefined | null): boolean {
  const a = normalizeAddr(addr);
  if (a === "::1" || a === "127.0.0.1" || a.startsWith("127.")) return true;
  const m = /^(\d+)\.(\d+)\.\d+\.\d+$/.exec(a);
  if (!m) return false; // IPv6 (incl. Tailscale fd7a::) or garbage
  const [o1, o2] = [Number(m[1]), Number(m[2])];
  return o1 === 10 || (o1 === 172 && o2 >= 16 && o2 <= 31) || (o1 === 192 && o2 === 168);
}

/** Headers a tunnel / reverse proxy adds. Their presence means the request did NOT originate
 *  on this PC even if the TCP peer is 127.0.0.1 (cloudflared, ngrok, `tailscale serve`). */
const FORWARD_HEADERS = ["x-forwarded-for", "forwarded", "x-real-ip", "cf-connecting-ip", "cf-ray", "tailscale-user-login"];

export function isForwarded(headers: Record<string, string | string[] | undefined> = {}): boolean {
  return FORWARD_HEADERS.some((h) => headers[h] !== undefined);
}

/** A request from another machine, whatever the transport. */
export function isRemote(remoteAddress: string | undefined, headers: Record<string, string | string[] | undefined> = {}): boolean {
  return isForwarded(headers) || !isLocalAddr(remoteAddress);
}

export interface GuardInput {
  method: string | undefined;
  url: string | undefined;
  remoteAddress: string | undefined;
  headers?: Record<string, string | string[] | undefined>;
  /** extra addresses that keep write access (e.g. the owner's phone's Tailscale IP) */
  allowWrite?: string[];
}

/** True if the request may be forwarded to the API. Non-`/api` paths are never restricted. */
export function apiAllowed({ method, url, remoteAddress, headers = {}, allowWrite = [] }: GuardInput): boolean {
  const path = (url ?? "").split("?")[0] ?? "";
  if (!path.startsWith("/api/")) return true;
  const m = (method ?? "GET").toUpperCase();
  if (READ_METHODS.has(m)) return true;
  if (m === "POST" && READ_ONLY_POSTS.some((re) => re.test(path))) return true;
  if (isForwarded(headers)) return false;
  const a = normalizeAddr(remoteAddress);
  return isLocalAddr(a) || allowWrite.map(normalizeAddr).includes(a);
}
