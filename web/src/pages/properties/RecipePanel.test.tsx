// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import { RecipePanel } from "./RecipePanel";

type Call = { method: string; path: string; body: any };
const RECIPE = "format: prayoga-properties-recipe\nversion: 1\nsource: {project: current}\ncalculations:\n  - calculator: electronic.bands\n";
const job = (id: string, kind: string, status = "succeeded") => ({ id, kind, status, queue: "default", progress: 1, message: "",
  metric: null, error: "", time_limit_s: 600, cpu_seconds: 0, created_at: "", started_at: null, finished_at: null, owner_id: 1,
  product: "properties", project_id: "p1" });

function server(calls: Call[], runs: unknown[], check: Record<string, unknown>) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
    if (path === "/properties/recipe/check") return json(check);
    if (path === "/properties/recipe/run") return json({ recipe_id: "r1", parts: 2, job: job("j1", "properties.electronic", "queued"), warnings: [], issues: [] }, 201);
    if (path.startsWith("/properties/recipe/runs")) return json(runs);
    if (path === "/properties/recipe/resume") return json({ recipe_id: body.recipe_id, part: 2, job: job("j2", "properties.geometric", "queued") }, 201);
    return json({ detail: "not found" }, 404);
  });
}

const project = { id: "p1", name: "Haldane", product: "properties", jobs: [], files: [] } as unknown as ProjectDetail;
const OK = { ok: true, issues: [{ level: "warning", code: "source.model_changed", where: "source.model_sha256", message: "not the same model" }],
  recipe: { calculations: [{ calculator: "electronic.bands", engine: "native", inputs: {} },
    { calculator: "geometric.ahc", engine: "native", inputs: {}, check: [{ kind: "validation", quantity: "sigma" }] }] },
  model_name: "haldane_model.json", calculations: [{ calculator: "electronic.bands", index: 0, cost: { kpoints: 100, matrix: 2, seconds: 0.1 } },
    { calculator: "geometric.ahc", index: 1, cost: { kpoints: 144, matrix: 2, seconds: 0.1 } }],
  parts: [{ family: "electronic", calculations: [0] }, { family: "geometric", calculations: [1] }] };

function wrap(node: ReactNode) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}
  </QueryClientProvider></MantineProvider>);
}

test("check, then queue a recipe; runs show one status and the checks", async () => {
  const calls: Call[] = [];
  const runs = [{ recipe_id: "r0", name: "Earlier recipe", sha256: "a".repeat(64), parts: 2, count: 3, status: "succeeded",
    jobs: [job("a", "properties.electronic"), job("b", "properties.geometric")], stopped: null, checks: { passed: 1, failed: 1 },
    created_at: null }];
  vi.stubGlobal("fetch", server(calls, runs, OK));
  wrap(<RecipePanel project={project} modelFile="f1" />);
  expect(await screen.findByText("Earlier recipe")).toBeTruthy();
  expect(screen.getByText(/parts 2 \/ 2/)).toBeTruthy();
  expect(screen.getByTestId("recipe-checks").textContent).toContain("1 passed · 1 failed");
  expect((screen.getByTestId("recipe-run") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(screen.getByTestId("recipe-text"), { target: { value: RECIPE } });
  await userEvent.click(screen.getByTestId("recipe-check"));
  expect(await screen.findByTestId("recipe-parts")).toBeTruthy();
  expect(screen.getByTestId("recipe-parts").textContent).toContain("2 jobs");
  expect(screen.getByText("not the same model")).toBeTruthy();
  const chk = calls.find((c) => c.path === "/properties/recipe/check")!;
  expect(chk.body).toEqual({ project_id: "p1", model_file: "f1", recipe: RECIPE });
  await waitFor(() => expect((screen.getByTestId("recipe-run") as HTMLButtonElement).disabled).toBe(false));
  await userEvent.click(screen.getByTestId("recipe-run"));
  await waitFor(() => expect(calls.some((c) => c.path === "/properties/recipe/run" && c.method === "POST")).toBe(true));
  vi.unstubAllGlobals();
});

test("a recipe with errors cannot be queued", async () => {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", server(calls, [], { ok: false, recipe: null,
    issues: [{ level: "error", code: "calculation.unknown", where: "calculations[0].calculator", message: "unknown property" }] }));
  wrap(<RecipePanel project={project} modelFile="f1" />);
  fireEvent.change(screen.getByTestId("recipe-text"), { target: { value: "{\"format\": \"x\"}" } });
  await userEvent.click(screen.getByTestId("recipe-check"));
  expect(await screen.findByText("unknown property")).toBeTruthy();
  expect((screen.getByTestId("recipe-run") as HTMLButtonElement).disabled).toBe(true);
  expect(calls.find((c) => c.path === "/properties/recipe/check")!.body.recipe).toEqual({ format: "x" });
  vi.unstubAllGlobals();
});

test("a stopped recipe run says why and resumes", async () => {
  const calls: Call[] = [];
  const runs = [{ recipe_id: "r9", name: "Stalled", sha256: "b".repeat(64), parts: 2, count: 2, status: "stopped",
    jobs: [job("a", "properties.electronic")], stopped: "Part 2 was never queued after part 1 finished",
    checks: { passed: 0, failed: 0 }, created_at: null, resumable: true, resume_from: 2 }];
  vi.stubGlobal("fetch", server(calls, runs, OK));
  wrap(<RecipePanel project={project} modelFile="f1" />);
  expect(await screen.findByText(/never queued/)).toBeTruthy();
  await userEvent.click(screen.getByTestId("recipe-resume-r9"));
  await waitFor(() => expect(calls.some((c) => c.path === "/properties/recipe/resume")).toBe(true));
  expect(calls.find((c) => c.path === "/properties/recipe/resume")!.body).toEqual({ project_id: "p1", recipe_id: "r9" });
  vi.unstubAllGlobals();
});

test("choose calculations: what cannot run here is unticked with the reason, Queue selected sends them", async () => {
  const calls: Call[] = [];
  const check = { ...OK, ok: false, can_run: true, runnable: [0, 1], done: [0], default_selection: [1],
    recipe: { calculations: [...OK.recipe.calculations, { calculator: "boltzmann.transport", engine: "postw90", inputs: {} }] },
    calculations: [...OK.calculations, { calculator: "boltzmann.transport", index: 2, cost: null,
      refused: "Boltzmann transport: postw90.x runs on the Quantum ESPRESSO worker, which this server does not have." }],
    progress: { sha256: "c".repeat(64), model_file: "f1", name: "O0", count: 3, done: [0], remaining: [1, 2], complete: false,
      runs: ["r0"], checks: { passed: 0, failed: 0, not_run: 2 } } };
  vi.stubGlobal("fetch", server(calls, [], check));
  wrap(<RecipePanel project={project} modelFile="f1" />);
  fireEvent.change(screen.getByTestId("recipe-text"), { target: { value: RECIPE } });
  await userEvent.click(screen.getByTestId("recipe-check"));
  const box = async (n: number) => (await screen.findByTestId(`recipe-select-${n}`)) as HTMLInputElement;
  expect((await box(1)).checked).toBe(false);                  // ran before
  expect((await box(2)).checked).toBe(true);
  expect((await box(3)).checked).toBe(false);
  expect((await box(3)).disabled).toBe(true);                  // cannot run here: the reason is shown
  expect(screen.getByText(/Quantum ESPRESSO worker/)).toBeTruthy();
  expect(screen.getByTestId("recipe-done-1")).toBeTruthy();
  expect(screen.getByTestId("recipe-progress").textContent).toContain("still to run: 2, 3");
  expect(screen.getByTestId("recipe-skipped").textContent).toContain("3. boltzmann.transport");
  expect(screen.getByTestId("recipe-run").textContent).toContain("1 of 3");
  await userEvent.click(await box(1));                         // run 1 again as well
  expect(screen.getByTestId("recipe-run").textContent).toContain("2 of 3");
  await userEvent.click(screen.getByTestId("recipe-run"));
  await waitFor(() => expect(calls.some((c) => c.path === "/properties/recipe/run")).toBe(true));
  expect(calls.find((c) => c.path === "/properties/recipe/run")!.body.only).toEqual([1, 2]);
  vi.unstubAllGlobals();
});

test("nothing chosen: Queue selected is off", async () => {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", server(calls, [], { ...OK, can_run: true, default_selection: [0, 1] }));
  wrap(<RecipePanel project={project} modelFile="f1" />);
  fireEvent.change(screen.getByTestId("recipe-text"), { target: { value: RECIPE } });
  await userEvent.click(screen.getByTestId("recipe-check"));
  await userEvent.click(await screen.findByTestId("recipe-select-1"));
  await userEvent.click(screen.getByTestId("recipe-select-2"));
  expect((screen.getByTestId("recipe-run") as HTMLButtonElement).disabled).toBe(true);
  vi.unstubAllGlobals();
});

test("runs show calculations skipped by choice, checks not run and whether the recipe is complete", async () => {
  const calls: Call[] = [];
  const runs = [
    { recipe_id: "r2", name: "O0", sha256: "c".repeat(64), parts: 1, count: 3, status: "succeeded",
      jobs: [job("c", "properties.boltzmann")], stopped: null, checks: { passed: 1, failed: 0, not_run: 0 }, created_at: null,
      selected: [2], skipped: [], recipe: { count: 3, done: [0, 1, 2], remaining: [], complete: true } },
    { recipe_id: "r1", name: "O0", sha256: "c".repeat(64), parts: 1, count: 3, status: "succeeded",
      jobs: [job("a", "properties.geometric")], stopped: null, checks: { passed: 2, failed: 0, not_run: 1 }, created_at: null,
      selected: [0, 1], skipped: [{ index: 2, calculator: "boltzmann.transport", reason: "skipped by choice", checks: 1 }],
      recipe: { count: 3, done: [0, 1, 2], remaining: [], complete: true } }];
  vi.stubGlobal("fetch", server(calls, runs, OK));
  wrap(<RecipePanel project={project} modelFile="f1" />);
  expect((await screen.findByTestId("recipe-skipped-r1")).textContent).toContain("3. boltzmann.transport: skipped by choice");
  expect(screen.getAllByTestId("recipe-checks")[1].textContent).toContain("2 passed · 1 not run");
  expect(screen.getAllByTestId("recipe-complete")).toHaveLength(2);
  vi.unstubAllGlobals();
});
