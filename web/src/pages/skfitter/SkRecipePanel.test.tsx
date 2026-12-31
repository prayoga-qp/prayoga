// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The SKFitter recipe panel: check (YAML or skfitter.toml), fill the form, run the recipe; the checks of a recipe fit.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { looksLikeToml, recipeOverrides, type DftResult, type SkRecipeCheck } from "../../lib/skfitter";
import { RecipeChecksCard, SkRecipePanel } from "./SkRecipePanel";
import { recipeBoxOpen } from "./SetupStep";

const post = vi.fn();
vi.mock("../../lib/api", async (orig) => ({ ...(await orig<typeof import("../../lib/api")>()),
  post: (...a: unknown[]) => post(...a) }));

const setup = { cfg: { orbital_config: { C: ["pz"] }, magnetic_orbitals: {}, n_bands_below: 1, n_bands_above: 1, n_neighbors: 3,
  include_soc: false, non_orthogonal: true }, opts: { method: "ls", n_starts: 8 }, seed: "graphene",
  start: { set: "harrison", initial: { lambda_C_p: 0.0077 }, bounds: { lambda_C_p: [0.0076, 0.0078] }, fix: { e_C_s: -8 } } };
const recipe = { name: "Graphene-Basic", seed: "graphene", start: setup.start,
  checks: [{ quantity: "errors_meV.rmse", value: 46.9, abs: 7.03, kind: "regression", source: "reference" },
    { quantity: "errors_meV.rmse", max: 60, kind: "validation", source: "paper" }] };
const good = { ok: true, issues: [{ level: "warning", code: "x", where: "source.sha256.xml", message: "another file" }],
  notes: ["[dft] is not used: the recipe runs on this project's DFT files"], recipe, text: "format: …", sha256: "a".repeat(64),
  setup } as unknown as SkRecipeCheck;
const dft = { dft: { code: "vasp", files: { vasprun: "f1" }, cache_file: "c" }, meta: { elements: ["C"] } } as unknown as DftResult;

function Harness({ onFill = vi.fn(), onStarted = vi.fn() }) {
  return (
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <SkRecipePanel projectId="p1" dftJobId="d1" dft={dft} seed="graphene" onFill={onFill} onStarted={onStarted} />
      </MantineProvider>
    </QueryClientProvider>
  );
}

describe("SKFitter recipe panel", () => {
  it("helpers: a skfitter.toml by name or tables; the form's fixed values from a recipe's start", () => {
    expect(looksLikeToml("x", "skfitter.toml")).toBe(true);
    expect(looksLikeToml("x", "skfitter_recipe.yaml")).toBe(false);
    expect(looksLikeToml('name = "g"\n[model]\norbitals = { C = ["pz"] }\n')).toBe(true);
    expect(looksLikeToml("format: prayoga-skfitter-recipe\nmodel:\n  orbitals: {C: [pz]}\n")).toBe(false);
    expect(recipeOverrides(setup.start as never)).toEqual({ lambda_C_p: [0.0077, 0.0076, 0.0078], e_C_s: [-8, -8 - 1e-6, -8 + 1e-6] });
  });

  it("checks a recipe, shows issues, notes, summary and checks, fills the form and runs it", async () => {
    post.mockImplementation(async (path: string) => (path === "/jobs" ? { id: "fit1" } : good));
    const onFill = vi.fn();
    const onStarted = vi.fn();
    render(<Harness onFill={onFill} onStarted={onStarted} />);
    expect(screen.getByTestId("sk-recipe-run")).toBeDisabled();
    await userEvent.type(screen.getByTestId("sk-recipe-text"), "format: prayoga-skfitter-recipe");
    await userEvent.click(screen.getByTestId("sk-recipe-check"));
    expect(post).toHaveBeenCalledWith("/skfitter/recipes/check", { dft_job_id: "d1", recipe: "format: prayoga-skfitter-recipe",
      toml: false });
    expect(await screen.findByText(/another file/)).toBeInTheDocument();
    expect(screen.getByText(/runs on this project's DFT files/)).toBeInTheDocument();
    expect(screen.getByTestId("sk-recipe-summary")).toHaveTextContent("Graphene-Basic: C pz · 1 below / 1 above E_F · 3 shells · overlaps");
    expect(screen.getByTestId("sk-recipe-checks")).toHaveTextContent("at most 60");
    await userEvent.click(screen.getByTestId("sk-recipe-fill"));
    expect(onFill).toHaveBeenCalledWith(setup);
    await userEvent.click(screen.getByTestId("sk-recipe-run"));
    expect(post).toHaveBeenLastCalledWith("/jobs", { kind: "skfitter.fit", project_id: "p1", params: {
      dft: dft.dft, elements: ["C"], cfg: {}, recipe, seed: "graphene" } });
    expect(onStarted).toHaveBeenCalledWith("fit1", setup);
  });

  it("a skfitter.toml is sent as one; a recipe with errors cannot run", async () => {
    post.mockResolvedValue({ ok: false, issues: [{ level: "error", code: "model.unknown_key", where: "model.orbital",
      message: "unknown key 'orbital'" }], notes: [], recipe: null, text: null, sha256: null, setup: null });
    render(<Harness />);
    await userEvent.click(screen.getByTestId("sk-recipe-text"));
    await userEvent.paste("[model]\nbands_below = 2");
    expect(screen.getByTestId("sk-recipe-toml")).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("sk-recipe-check"));
    expect(post).toHaveBeenLastCalledWith("/skfitter/recipes/check", expect.objectContaining({ recipe: "[model]\nbands_below = 2", toml: true }));
    expect(await screen.findByText(/unknown key 'orbital'/)).toBeInTheDocument();
    expect(screen.getByTestId("sk-recipe-run")).toBeDisabled();
    expect(screen.getByTestId("sk-recipe-fill")).toBeDisabled();
  });

  it("shows a recipe fit's checks passed and failed", () => {
    render(<MantineProvider><RecipeChecksCard recipe={{ name: "MnTe", notes: ["a note"], checks: [
      { quantity: "errors_meV.rmse", kind: "validation", passed: true, message: "errors_meV.rmse = 71.64 (expected 71.64 ± 1)",
        source: "SKFitter 1.1.4" },
      { quantity: "edges_eV.tb.gap", kind: "regression", passed: false, message: "edges_eV.tb.gap = 1.6 (expected 1.43 ± 0.05)" }] }} />
    </MantineProvider>);
    expect(screen.getByTestId("sk-recipe-result")).toHaveTextContent("checks 1 passed · 1 failed");
    expect(screen.getByText(/PASS \[validation\] errors_meV.rmse = 71.64/)).toBeInTheDocument();
    expect(screen.getByText(/FAIL \[regression\] edges_eV.tb.gap/)).toHaveAttribute("data-passed", "false");
    expect(screen.getByText("a note")).toBeInTheDocument();
  });
});

describe("the recipe box on the set-up step", () => {
  it("is open while the project has no fit, collapsed once it has one", () => {
    const fit = (status: string) => ({ kind: "skfitter.fit", status }) as never;
    expect(recipeBoxOpen({ jobs: [] }, {})).toBe(true);
    expect(recipeBoxOpen({ jobs: [fit("failed"), { kind: "skfitter.model", status: "succeeded" } as never] }, {})).toBe(true);
    expect(recipeBoxOpen({ jobs: [fit("succeeded")] }, {})).toBe(false);
    expect(recipeBoxOpen({ jobs: [] }, { fit_job: "j1" })).toBe(false);
  });
});
