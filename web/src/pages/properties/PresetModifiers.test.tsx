// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A continued illustrative project whose calculations need model changes: the banner applies them with one
// properties.modify job and disappears once the model carries them.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { ProjectDetail } from "../../lib/api";
import { defaultPropertiesMemory, type PropertiesMemory } from "../../lib/properties";
import { PresetModifiers, presetApplied } from "./PresetModifiers";

const MODS = [{ kind: "rashba", lam: 0.05 }, { kind: "exchange", energy: 0.1, direction: [0, 0, 1] }];
const project = { id: "p1", name: "x", product: "properties", settings: {}, files: [], jobs: [] } as unknown as ProjectDetail;

describe("the example's model changes", () => {
  it("knows when they are applied", () => {
    expect(presetApplied(MODS, undefined)).toBe(false);
    expect(presetApplied(MODS, [{ kind: "spinful", auto: true }, { kind: "rashba" }, { kind: "exchange" }])).toBe(true);
    expect(presetApplied(MODS, [{ kind: "rashba" }])).toBe(false);
  });

  it("applies them with one job", async () => {
    const calls: { path: string; body: any }[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      calls.push({ path, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { "Content-Type": "application/json" } });
      if (path === "/jobs" && init?.method === "POST") return json({ id: "j9", kind: "properties.modify", status: "queued" }, 201);
      return json({ id: "j9", kind: "properties.modify", status: "queued" });
    }));
    const remember = vi.fn();
    const mem: PropertiesMemory = { ...defaultPropertiesMemory(), model_file: "mf1", summary: { modifiers: [] } as any,
      preset: { kind: "continue", example: "graphene-rashba", name: "Graphene-Rashba", what: "", calculations: [], modifiers: MODS } };
    render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <PresetModifiers project={project} mem={mem} remember={remember} /></QueryClientProvider></MantineProvider>);
    expect(screen.getByTestId("preset-modifiers")).toHaveTextContent("Rashba λ_R = 0.05 eV (pz) · exchange 0.1 eV along");
    await userEvent.click(screen.getByTestId("apply-preset-modifiers"));
    await waitFor(() => expect(remember).toHaveBeenCalledWith(expect.objectContaining({ modify_job: "j9", base_file: "mf1" })));
    expect(calls.find((c) => c.path === "/jobs")!.body).toEqual({ kind: "properties.modify", project_id: "p1",
      params: { model_file: "mf1", modifiers: MODS } });
    vi.unstubAllGlobals();
  });
});
