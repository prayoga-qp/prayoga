// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider, Text } from "@mantine/core";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { nestingWarning } from "./nesting";

describe("invalid HTML nesting", () => {
  it("recognises React's warnings", () => {
    expect(nestingWarning(["In HTML, %s cannot be a descendant of <%s>.\nThis will cause a hydration error.", "<div>", "p"]))
      .toBe("In HTML, <div> cannot be a descendant of <p>.");
    expect(nestingWarning(["In HTML, <p> cannot contain a nested <p>."])).toContain("nested");
    expect(nestingWarning(["Warning: Each child in a list should have a unique key"])).toBeNull();
  });
  it("React reports a <div> inside a Text (<p>), and a Text rendered as a div is fine", () => {
    const seen: unknown[][] = [];
    const spy = vi.spyOn(console, "error").mockImplementation((...a: unknown[]) => { seen.push(a); });
    try {
      render(<MantineProvider><Text component="div"><div>ok</div></Text></MantineProvider>);
      expect(seen.some((a) => nestingWarning(a))).toBe(false);
      render(<MantineProvider><Text><div>bad</div></Text></MantineProvider>);
      expect(seen.some((a) => nestingWarning(a))).toBe(true);
    } finally {
      spy.mockRestore();
    }
  });
});
