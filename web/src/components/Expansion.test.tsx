// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MantineProvider } from "@mantine/core";
import { Expansion } from "./Expansion";
import { EXPANSION, EXPANSION_MARKS, expansionSegments } from "../lib/branding";

describe("PRAYOGA expansion", () => {
  it("marks the letters that spell PRAYOGA, with Yo as two letters", () => {
    const marked = expansionSegments().filter((s) => s.marked).map((s) => s.text);
    expect(marked).toEqual(["P", "R", "A", "Yo", "G", "A"]);
    expect(marked.join("").toUpperCase()).toBe("PRAYOGA");
    expect(expansionSegments().map((s) => s.text).join("")).toBe(EXPANSION);
    expect(EXPANSION_MARKS.length).toBe(6);
  });

  it("renders the marked form from the ranges, the text unchanged", () => {
    render(<MantineProvider><Expansion marked /></MantineProvider>);
    const el = screen.getByTestId("expansion");
    expect(el.textContent).toBe(EXPANSION);
    expect(Array.from(el.querySelectorAll("[data-mark]")).map((m) => m.textContent)).toEqual(["P", "R", "A", "Yo", "G", "A"]);
  });
});
