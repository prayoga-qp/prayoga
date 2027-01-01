// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { vi } from "vitest";
import type { Recipe } from "../../lib/qe";
import { parseLevels, ScfPanel, withLadder, withScfPreset } from "./ScfTools";

const BASE: Recipe = { name: "x", electrons: { conv_thr: 1e-10 }, structure: {}, species: {} } as Recipe;

describe("SCF tab: presets and fields (1.0.1)", () => {
  it("the presets fill the fields; Default leaves pw.x's own", () => {
    const m = withScfPreset(BASE, "magnetic");
    expect(m.electrons).toEqual({ conv_thr: 1e-10, mixing_beta: 0.1 });
    expect(m.extra).toEqual({ electrons: { mixing_ndim: 12 } });
    expect(m.convergence).toEqual({ accept: [1e-8, 1e-7, 1e-6] });
    expect(withScfPreset({ ...BASE, electrons: { conv_thr: 1e-6 } } as Recipe, "magnetic").electrons.conv_thr).toBe(1e-9);
    const s = withScfPreset(m, "slab");
    expect(s.electrons).toEqual({ conv_thr: 1e-10, mixing_beta: 0.2 });
    expect(s.extra).toEqual({ electrons: { mixing_mode: "local-TF" } });
    expect(s.convergence).toBeUndefined();
    const d = withScfPreset(s, "default");
    expect(d).toEqual(BASE);
    expect(withLadder({ ...BASE, electrons: { conv_thr: 1e-7 } } as Recipe, true).convergence).toEqual({ accept: [1e-6] });
    expect(withLadder(m, false).convergence).toBeUndefined();
    expect(parseLevels("1e-8, 1e-7 1e-6")).toEqual([1e-8, 1e-7, 1e-6]);
    expect(parseLevels("1e-8, x")).toBeNull();
  });

  it("clicking a preset fills the tab's fields; editing a field writes the recipe", async () => {
    const seen = vi.fn();
    function Host() {
      const [r, setR] = useState<Recipe>(BASE);
      return <ScfPanel recipe={r} onChange={(n) => { seen(n); setR(n); }} />;
    }
    render(<MantineProvider><Host /></MantineProvider>);
    expect(screen.getByTestId("scf-ladder")).not.toBeChecked();
    await userEvent.click(screen.getByTestId("scf-preset-magnetic"));
    const tab = screen.getByTestId("scf-tab");
    expect((within(tab).getByRole("textbox", { name: /^mixing_beta/ }) as HTMLInputElement).value).toBe("0.1");
    expect((within(tab).getByRole("textbox", { name: /^mixing_ndim/ }) as HTMLInputElement).value).toBe("12");
    expect(screen.getByTestId("scf-ladder")).toBeChecked();
    expect((screen.getByTestId("scf-ladder-accept") as HTMLInputElement).value).toBe("1e-8, 1e-7, 1e-6");
    await userEvent.click(screen.getByTestId("scf-preset-slab"));
    expect(within(screen.getByTestId("scf-mixing-mode")).getByRole("radio", { name: "local-TF" })).toBeChecked();
    expect(screen.getByTestId("scf-ladder")).not.toBeChecked();
    await userEvent.click(within(screen.getByTestId("scf-diagonalization")).getByRole("radio", { name: "ppcg" }));
    expect(seen.mock.calls.at(-1)![0].extra.electrons).toEqual({ mixing_mode: "local-TF", diagonalization: "ppcg" });
    await userEvent.click(screen.getByTestId("scf-ladder"));
    const acc = screen.getByTestId("scf-ladder-accept");
    await userEvent.clear(acc);
    await userEvent.type(acc, "1e-9, 1e-8");
    expect(seen.mock.calls.at(-1)![0].convergence.accept).toEqual([1e-9, 1e-8]);
  });
});
