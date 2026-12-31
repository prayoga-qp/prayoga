// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { render, screen, waitFor } from "@testing-library/react";
import katex from "katex";
import registry from "../pages/properties/fixtures/registry.json";
import { Formula } from "./Formula";

describe("formulas with KaTeX", () => {
  it("every calculator's formula typesets without an error", () => {
    const formulas = registry.calculators.map((c) => [c.id, c.formula] as const);
    expect(formulas.length).toBeGreaterThan(10);
    for (const [id, tex] of formulas) {
      expect(tex, id).not.toBe("");
      expect(() => katex.renderToString(tex, { throwOnError: true, displayMode: true }), id).not.toThrow();
    }
  });

  it("shows readable text first, then the typeset formula", async () => {
    const tex = String.raw`\sigma_{\alpha\beta} = -\frac{e^2}{\hbar}\frac{1}{V N_k}\sum_{\mathbf k}\sum_n f_n\,\Omega_{n,\alpha\beta}`;
    render(<MantineProvider><Formula tex={tex} testId="f" /></MantineProvider>);
    expect(screen.getByTestId("f")).toHaveTextContent("e²/ħ");
    await waitFor(() => expect(screen.getByTestId("f").querySelector(".katex")).not.toBeNull());
    expect(screen.getByTestId("f").querySelector("annotation")?.textContent).toBe(tex);     // MathML keeps the TeX
    expect(screen.getByTestId("f")).toHaveAttribute("title", tex);
  });
});
