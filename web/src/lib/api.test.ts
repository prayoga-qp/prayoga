// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { ApiError, formatBytes, formatDate, formatLimit, parseServerTime, parseSSE, type LimitSpec } from "./api";
import { splitIssuer } from "./auth";

const spec = (over: Partial<LimitSpec>): LimitSpec => ({
  key: "x.y", label: "X", kind: "int", unit: "", help: "", choices: [], product: "x", fallback: 0, plans: {}, ...over,
});

describe("ApiError", () => {
  it("keeps the limit of a refused request", () => {
    const e = new ApiError(403, { detail: "Too many.", limit: "storage.max_projects", allowed: 3, requested: 4 });
    expect(e.message).toBe("Too many.");
    expect(e.isLimit).toBe(true);
    expect(e.limit).toBe("storage.max_projects");
    expect(e.allowed).toBe(3);
  });
  it("is not a limit without a limit key", () => {
    expect(new ApiError(403, { detail: "Administrators only." }).isLimit).toBe(false);
  });
  it("formats FastAPI validation errors", () => {
    const e = new ApiError(422, { detail: [{ loc: ["body", "name"], msg: "Field required" }] });
    expect(e.message).toBe("name: Field required");
  });
  it("explains network failures", () => {
    expect(new ApiError(0, null).message).toMatch(/cannot be reached/);
  });
});

describe("parseSSE", () => {
  it("splits complete events and keeps the rest", () => {
    const { events, rest } = parseSSE('event: job\ndata: {"a":1}\n\n: keep-alive\n\nevent: job\ndata: {"a"');
    expect(events).toEqual([{ event: "job", data: '{"a":1}' }]);
    expect(rest).toBe('event: job\ndata: {"a"');
  });
  it("handles CRLF and multi-line data", () => {
    const { events } = parseSSE("data: one\r\ndata: two\r\n\r\n");
    expect(events).toEqual([{ event: "message", data: "one\ntwo" }]);
  });
});

describe("formatting", () => {
  it("formats limits by unit", () => {
    expect(formatLimit(spec({ kind: "bool" }), true)).toBe("On");
    expect(formatLimit(spec({ unit: "s" }), 900)).toBe("15 min");
    expect(formatLimit(spec({ unit: "s" }), 14400)).toBe("4 h");
    expect(formatLimit(spec({ unit: "MB" }), 2048)).toBe("2 GB");
    expect(formatLimit(spec({ unit: "MB" }), 200)).toBe("200 MB");
    expect(formatLimit(spec({ unit: "points" }), 40000)).toMatch(/^40.000 points$/);
  });
  it("formats bytes", () => {
    expect(formatBytes(500)).toBe("500 B");
    expect(formatBytes(2 * 1024 * 1024)).toBe("2.0 MB");
  });
});

describe("splitIssuer", () => {
  it("finds the Keycloak base URL and realm", () => {
    expect(splitIssuer("https://prayoga.example.org/auth/realms/prayoga")).toEqual({ url: "https://prayoga.example.org/auth", realm: "prayoga" });
    expect(() => splitIssuer("https://example.org/")).toThrow();
  });
});

describe("times from the server (1.0.1: the Wannier page's two time zones)", () => {
  it("reads a time without a zone as UTC, like one with Z", () => {
    expect(parseServerTime("2027-01-02T05:29:00").getTime()).toBe(Date.UTC(2027, 0, 2, 5, 29, 0));
    expect(parseServerTime("2027-01-02T05:29:00.123456").getTime()).toBe(parseServerTime("2027-01-02T05:29:00.123456Z").getTime());
    expect(parseServerTime("2027-01-02T05:29:00+05:30").getTime()).toBe(Date.UTC(2027, 0, 1, 23, 59, 0));
    expect(formatDate("2027-01-02T05:29:00", true)).toBe(formatDate("2027-01-02T05:29:00Z", true));
  });
});
