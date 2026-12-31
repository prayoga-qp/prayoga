// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Tests that record the requests a page makes (a stubbed fetch pushing {method, path, body}): find a request by what it
// is, not by its index. Under load (a full Windows run) a page can make an extra request or make them in another
// order, and calls[1] is then the wrong one.
import { waitFor } from "@testing-library/react";
import { expect } from "vitest";

export type RecordedCall = { method?: string; path: string; body?: any };
export type CallMatch = { path?: string | RegExp; method?: string; body?: Record<string, unknown> };

function matches(c: RecordedCall, m: CallMatch): boolean {
  if (m.method && (c.method ?? "GET") !== m.method) return false;
  if (typeof m.path === "string" && c.path !== m.path) return false;
  if (m.path instanceof RegExp && !m.path.test(c.path)) return false;
  if (m.body) {
    try {
      expect(c.body).toMatchObject(m.body);
    } catch {
      return false;
    }
  }
  return true;
}

/** The requests that match (in the order they were made). */
export function callsTo(calls: RecordedCall[], m: CallMatch): RecordedCall[] {
  return calls.filter((c) => matches(c, m));
}

/** Waits (up to ``timeout`` ms) for a request that matches and returns the last such request. */
export async function findCall(calls: RecordedCall[], m: CallMatch, timeout = 5000): Promise<RecordedCall> {
  return waitFor(() => {
    const found = callsTo(calls, m);
    expect(found.length, `no request matching ${JSON.stringify({ ...m, path: String(m.path ?? "") })}`).toBeGreaterThan(0);
    return found[found.length - 1];
  }, { timeout });
}

/** Waits until at least ``n`` requests match and returns them all. */
export async function findCalls(calls: RecordedCall[], m: CallMatch, n: number, timeout = 5000): Promise<RecordedCall[]> {
  return waitFor(() => {
    const found = callsTo(calls, m);
    expect(found.length).toBeGreaterThanOrEqual(n);
    return found;
  }, { timeout });
}
