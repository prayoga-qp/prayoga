// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { beforeEach, describe, expect, it } from "vitest";
import { getMoved } from "./legacyStorage";

describe("getMoved (COMPAT: storage keys from before the PRAYOGA rename)", () => {
  beforeEach(() => localStorage.clear());

  it("moves a value kept under the old key", () => {
    localStorage.setItem("prayog.edges.p1", "x");
    expect(getMoved(localStorage, "prayoga.edges.p1")).toBe("x");
    expect(localStorage.getItem("prayoga.edges.p1")).toBe("x");
    expect(localStorage.getItem("prayog.edges.p1")).toBeNull();
  });

  it("prefers the new key and leaves an old one alone then", () => {
    localStorage.setItem("prayog.edges.p1", "old");
    localStorage.setItem("prayoga.edges.p1", "new");
    expect(getMoved(localStorage, "prayoga.edges.p1")).toBe("new");
  });

  it("returns null when neither is set, and without storage", () => {
    expect(getMoved(localStorage, "prayoga.devToken")).toBeNull();
    expect(getMoved(null, "prayoga.devToken")).toBeNull();
  });
});
