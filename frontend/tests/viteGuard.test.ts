import { describe, expect, it } from "vitest";
import { apiAllowed, isLocalAddr } from "../vite.guard";

const req = (method: string, url: string, remoteAddress: string, headers = {}) =>
  apiAllowed({ method, url, remoteAddress, headers });

describe("vite read-only guard", () => {
  it("lets every address read", () => {
    for (const a of ["127.0.0.1", "192.168.0.5", "100.99.181.42", "fd7a:115c:a1e0::1", "8.8.8.8"])
      expect(req("GET", "/api/v1/instruments", a)).toBe(true);
  });

  it("lets the host and its LAN write, incl. IPv4-mapped IPv6", () => {
    for (const a of ["127.0.0.1", "::1", "::ffff:127.0.0.1", "192.168.0.235", "10.1.2.3", "172.20.0.4", "::ffff:192.168.1.9"])
      expect(req("PATCH", "/api/v1/config", a)).toBe(true);
  });

  it("blocks writes from Tailscale peers and the internet", () => {
    for (const a of ["100.99.181.42", "::ffff:100.64.0.1", "100.127.255.254", "fd7a:115c:a1e0::5", "8.8.8.8", "172.32.0.1", ""])
      for (const m of ["POST", "PATCH", "PUT", "DELETE"])
        expect(req(m, "/api/v1/instruments/2", a)).toBe(false);
  });

  it("allows the read-only payoff POST for viewers", () => {
    expect(req("POST", "/api/v1/instruments/2/option-strategies/payoff", "100.99.181.42")).toBe(true);
    expect(req("POST", "/api/v1/instruments/2/option-strategies/payoff?x=1", "100.99.181.42")).toBe(true);
    expect(req("POST", "/api/v1/runs", "100.99.181.42")).toBe(false);
  });

  it("does not trust loopback when the request was forwarded (tailscale serve / funnel)", () => {
    expect(req("DELETE", "/api/v1/instruments/2", "127.0.0.1", { "tailscale-user-login": "friend@x.com" })).toBe(false);
    expect(req("DELETE", "/api/v1/instruments/2", "127.0.0.1", { "x-forwarded-for": "1.2.3.4" })).toBe(false);
  });

  it("honours an explicit write allow-list and never touches non-api paths", () => {
    expect(apiAllowed({ method: "PATCH", url: "/api/v1/config", remoteAddress: "100.1.2.3", allowWrite: ["100.1.2.3"] })).toBe(true);
    expect(req("POST", "/somewhere/else", "100.99.181.42")).toBe(true);
  });

  it("classifies addresses", () => {
    expect(isLocalAddr("100.99.181.42")).toBe(false);
    expect(isLocalAddr("192.168.0.235")).toBe(true);
  });
});
