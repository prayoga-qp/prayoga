// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { render, screen, waitFor } from "@testing-library/react";
import { MantineProvider } from "@mantine/core";
import { describe, expect, it } from "vitest";
import { Markdown, parseMarkdown } from "./Markdown";

const GUIDE = `# Title

**Shows:** one *thing* and \`code\`.

## Steps

| Step | What |
| --- | --- |
| 1 | read [docs](https://example.org) |

* first
  continued
* second

1. one
2. two

> a note`;

describe("Markdown (the guides of the illustrative projects)", () => {
  it("splits the blocks", () => {
    expect(parseMarkdown(GUIDE).map((b) => b.kind)).toEqual(["h", "p", "h", "table", "ul", "ol", "quote"]);
    const ul = parseMarkdown(GUIDE)[4] as { items: string[] };
    expect(ul.items).toEqual(["first continued", "second"]);
  });
  it("renders headings, tables, lists and inline markup without raw HTML", () => {
    render(<MantineProvider><Markdown source={GUIDE + "\n\n<script>alert(1)</script>"} /></MantineProvider>);
    expect(screen.getByRole("heading", { name: "Title" })).toBeTruthy();
    expect(screen.getByText("Shows:").tagName).toBe("STRONG");
    expect(screen.getByRole("link", { name: "docs" }).getAttribute("href")).toBe("https://example.org");
    expect(screen.getByRole("table")).toBeTruthy();
    expect(screen.getByText("<script>alert(1)</script>")).toBeTruthy();       // shown as text
    expect(document.querySelector("script")).toBeNull();
  });
});

describe("Markdown with math (questions and answers, classes A7)", () => {
  it("typesets $...$ and $$...$$ only when asked; dollars stay text in the guides", async () => {
    render(<MantineProvider>
      <Markdown source={"Find $E_g$ and $$E = \\hbar\\omega$$ costs $5 and $6"} math testId="with" />
      <Markdown source={"Costs $5 and $6"} testId="without" />
    </MantineProvider>);
    const withMath = screen.getByTestId("with");
    expect(withMath.querySelectorAll("[data-math]").length).toBe(3);   // E_g, the display formula, "5 and " (a pair of $)
    expect(withMath.querySelector('[data-math="E_g"]')).not.toBeNull();
    expect(screen.getByTestId("without").textContent).toBe("Costs $5 and $6");
    expect(screen.getByTestId("without").querySelector("[data-math]")).toBeNull();
    await waitFor(() => expect(withMath.querySelector(".katex")).not.toBeNull());   // KaTeX loads and typesets
  });
});
