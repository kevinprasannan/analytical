// @vitest-environment node
import { EventEmitter } from "node:events";
import { describe, expect, it } from "vitest";
import { FailureLimiter, parseCookies, passwordMatches, safeNext, shareMiddleware } from "../vite.share";

const PW = "correct-horse";
let clock = 1_000_000;
const mw = shareMiddleware({ password: PW, log: () => {}, now: () => clock });

interface Out {
  status: number;
  headers: Record<string, string>;
  body: string;
  passed: boolean;
}

/** Drive the middleware with fake req/res (the repo's MSW test setup blocks real sockets). */
async function run(
  m: ReturnType<typeof shareMiddleware>,
  o: { method?: string; url?: string; headers?: Record<string, string>; remote?: string; body?: string },
): Promise<Out> {
  const req = Object.assign(new EventEmitter(), {
    method: o.method ?? "GET",
    url: o.url ?? "/",
    headers: Object.fromEntries(Object.entries(o.headers ?? {}).map(([k, v]) => [k.toLowerCase(), v])),
    socket: { remoteAddress: o.remote ?? "127.0.0.1" },
  });
  const out: Out = { status: 200, headers: {}, body: "", passed: false };
  const res = {
    statusCode: 200,
    setHeader: (k: string, v: string) => void (out.headers[k.toLowerCase()] = String(v)),
    end: (b?: string) => {
      out.status = res.statusCode;
      out.body = b ?? "";
    },
  };
  const done = Promise.resolve(
    (m as unknown as (a: unknown, b: unknown, c: () => void) => Promise<void>)(req, res, () => {
      out.passed = true;
    }),
  );
  queueMicrotask(() => {
    if (o.body) req.emit("data", Buffer.from(o.body));
    req.emit("end");
  });
  await done;
  return out;
}

// a forwarding header makes the request "remote", exactly as a tunnel would
const tunnel = { "x-forwarded-for": "203.0.113.9" };
const login = (password: string, next = "/", ip = "203.0.113.9") =>
  run(mw, {
    method: "POST",
    url: "/__auth/login",
    headers: { "content-type": "application/x-www-form-urlencoded", "x-forwarded-for": ip },
    body: new URLSearchParams({ password, next }).toString(),
  });
const cookieOf = (r: Out) => (r.headers["set-cookie"] ?? "").split(";")[0] ?? "";
const asViewer = (cookie: string) => ({ ...tunnel, cookie });

describe("share gate", () => {
  it("leaves local / LAN clients completely alone, writes included", async () => {
    expect((await run(mw, { url: "/" })).passed).toBe(true);
    expect((await run(mw, { method: "DELETE", url: "/api/v1/instruments/2" })).passed).toBe(true);
    expect((await run(mw, { method: "PATCH", url: "/api/v1/config", remote: "192.168.0.50" })).passed).toBe(true);
  });

  it("turns anonymous remote visitors away (login page for pages, 401 json for the API)", async () => {
    const page = await run(mw, { url: "/instruments/2", headers: tunnel });
    expect(page.status).toBe(401);
    expect(page.passed).toBe(false);
    expect(page.body).toContain('name="password"');
    const api = await run(mw, { url: "/api/v1/instruments", headers: tunnel });
    expect(api.status).toBe(401);
    expect(JSON.parse(api.body).title).toBe("Sign in required");
  });

  it("treats a tunnel that connects from 127.0.0.1 as remote, and a Tailscale peer too", async () => {
    expect((await run(mw, { url: "/", remote: "127.0.0.1", headers: { "cf-connecting-ip": "1.2.3.4" } })).status).toBe(401);
    expect((await run(mw, { url: "/", remote: "100.99.181.42" })).status).toBe(401);
  });

  it("rejects a wrong password and never issues a cookie", async () => {
    const r = await login("nope", "/", "198.51.100.1");
    expect(r.status).toBe(401);
    expect(r.headers["set-cookie"]).toBeUndefined();
    expect(r.body).toContain("Incorrect password");
  });

  it("logs in, then lets the viewer read but not change anything", async () => {
    const ok = await login(PW, "/instruments/2");
    expect(ok.status).toBe(303);
    expect(ok.headers["location"]).toBe("/instruments/2");
    expect(ok.headers["set-cookie"]).toMatch(/HttpOnly/);
    expect(ok.headers["set-cookie"]).toMatch(/SameSite=Lax/);
    const h = asViewer(cookieOf(ok));
    expect((await run(mw, { url: "/api/v1/instruments", headers: h })).passed).toBe(true);
    const del = await run(mw, { method: "DELETE", url: "/api/v1/instruments/2", headers: h });
    expect(del.status).toBe(403);
    expect(del.passed).toBe(false);
    expect((await run(mw, { method: "PATCH", url: "/api/v1/config", headers: h })).status).toBe(403);
    expect((await run(mw, { method: "POST", url: "/api/v1/runs", headers: h })).status).toBe(403);
    expect((await run(mw, { method: "POST", url: "/api/v1/instruments/2/option-strategies/payoff", headers: h })).passed).toBe(true);
  });

  it("marks the cookie Secure when the tunnel speaks https", async () => {
    const r = await run(mw, {
      method: "POST",
      url: "/__auth/login",
      headers: { "x-forwarded-for": "192.0.2.50", "x-forwarded-proto": "https" },
      body: new URLSearchParams({ password: PW }).toString(),
    });
    expect(r.headers["set-cookie"]).toMatch(/; Secure/);
  });

  it("logout invalidates the session", async () => {
    const h = asViewer(cookieOf(await login(PW, "/", "192.0.2.7")));
    expect((await run(mw, { url: "/api/v1/instruments", headers: h })).passed).toBe(true);
    await run(mw, { url: "/__auth/logout", headers: h });
    expect((await run(mw, { url: "/api/v1/instruments", headers: h })).status).toBe(401);
  });

  it("sessions expire after 12 hours", async () => {
    const h = asViewer(cookieOf(await login(PW, "/", "192.0.2.8")));
    expect((await run(mw, { url: "/api/v1/instruments", headers: h })).passed).toBe(true);
    clock += 12 * 3600_000 + 1;
    expect((await run(mw, { url: "/api/v1/instruments", headers: h })).status).toBe(401);
  });

  it("never redirects off-site after login", async () => {
    for (const evil of ["//evil.example", "https://evil.example", "/" + String.fromCharCode(92) + "evil.example", "/__auth/login"]) {
      expect((await login(PW, evil, "192.0.2.20")).headers["location"]).toBe("/");
    }
  });

  it("locks a client out after 5 wrong guesses — even the right password is refused", async () => {
    for (let i = 0; i < 5; i++) expect((await login("bad" + i, "/", "203.0.113.77")).status).toBe(401);
    const r = await login(PW, "/", "203.0.113.77");
    expect(r.status).toBe(429);
    expect(r.headers["retry-after"]).toBeTruthy();
    expect((await login(PW, "/", "203.0.113.78")).status).toBe(303); // another client is unaffected
  });

  it("fails closed when no password is configured", async () => {
    const off = shareMiddleware({ password: undefined, log: () => {} });
    expect((await run(off, { url: "/", headers: tunnel })).status).toBe(503);
    expect((await run(off, { url: "/" })).passed).toBe(true); // local still fine
  });
});

describe("helpers", () => {
  it("parses cookies and sanitises redirect targets", () => {
    expect(parseCookies("a=1; an_session=abc%20d; b=2")).toMatchObject({ a: "1", an_session: "abc d" });
    expect(safeNext("/x?y=1")).toBe("/x?y=1");
    expect(safeNext(null)).toBe("/");
  });
  it("compares passwords without leaking length", () => {
    expect(passwordMatches("abc", "abc")).toBe(true);
    expect(passwordMatches("abc", "abcd")).toBe(false);
    expect(passwordMatches("", "abc")).toBe(false);
  });
  it("FailureLimiter is a sliding window", () => {
    let t = 0;
    const l = new FailureLimiter(2, 1000, () => t);
    l.fail("k");
    l.fail("k");
    expect(l.retryAfter("k")).toBeGreaterThan(0);
    t = 1001;
    expect(l.retryAfter("k")).toBe(0);
  });
});
