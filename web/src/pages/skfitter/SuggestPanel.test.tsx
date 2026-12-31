// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phase C1: "Suggest orbitals" - the ranked table and the Add buttons.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { vi } from "vitest";
import { addFamily, applySuggested, suggestRows, type Cfg, type DftResult, type FitOptions, type SuggestResult } from "../../lib/skfitter";
import { SuggestPanel } from "./SuggestPanel";

const ch = (channel: string, in_model: boolean, absolute: number, weighted: number, missing: number | null, extra?: number) => {
  const [element, family] = channel.split(" ");
  return { channel, element, family, in_model, absolute, weighted, average: absolute / 3, missing_share: missing, centre_eV: -2.5,
    electrons: 1, filled: 0.5, extra_parameters: extra, symmetry: family === "p" ? { groups: ["pz", "pxy"], mixing: 0, site_symmetry: ["-6m2"] } : undefined };
};
const cfg0 = { orbital_config: { B: ["pz"], N: ["pz"] }, extra_sites: { X: [[0, 0, 0.5]] }, magnetic_orbitals: {} } as unknown as Cfg;
const result: SuggestResult = {
  channels: [ch("B p", true, 0.9, 0.8, null), ch("N p", true, 0.95, 0.9, null), ch("B s", false, 0.4, 0.3, 0.55, 4),
    ch("N s", false, 0.3, 0.05, 0.4, 4), ch("N d", false, 0.02, 0.01, 0.05, 9)],
  candidates: ["B s", "N s", "N d"], model_channels: ["B p", "N p"], cutoff: 0.1,
  suggested: { absolute: ["B s", "N s"], weighted: ["B s"] },
  suggested_config: { absolute: { B: ["pz", "s"], N: ["pz", "s"] }, weighted: { B: ["pz", "s"], N: ["pz"] } },
  missing_average: 0.21, unassigned_average: 0.04, unprojected: {}, unprojected_note: null, extra_sites: { X: ["s"] },
  band_numbers: [2, 6], n_k: 129, states: 645, states_left_out: 0, model_parameters: 7, energy_floor: -20,
  weights: { fermi_weight: 1, fermi_window: 0.5 }, cfg: cfg0,
};

vi.mock("../../lib/hooks", () => ({ useLiveJob: (id?: string) => ({ job: id ? { id, status: "succeeded", result } : undefined }) }));
const post = vi.fn();
vi.mock("../../lib/api", async (orig) => ({ ...(await orig<typeof import("../../lib/api")>()), post: (...a: unknown[]) => post(...a) }));

function Harness({ jobId }: { jobId?: string }) {
  const [cfg, setCfg] = useState<Cfg>(cfg0);
  const [job, setJob] = useState(jobId);
  return (
    <QueryClientProvider client={new QueryClient()}>
      <MantineProvider>
        <SuggestPanel projectId="p" dft={{ dft: { code: "espresso", files: {}, cache_file: "c" }, meta: { elements: ["B", "N"] } } as unknown as DftResult}
          cfg={cfg} opts={{ add_weight_at_fermi_bands: true, fermi_weight: 10, fermi_window: 1 } as FitOptions} setCfg={setCfg}
          jobId={job} onJob={setJob} />
        <pre data-testid="cfg">{JSON.stringify(cfg.orbital_config)}</pre>
      </MantineProvider>
    </QueryClientProvider>
  );
}
const orbitals = () => JSON.parse(screen.getByTestId("cfg").textContent ?? "{}");

describe("suggest orbitals", () => {
  it("helpers: rows, adding a family, applying a method", () => {
    expect(suggestRows(result).map((c) => c.channel)).toEqual(["B s", "N s", "N d", "N p", "B p"]);
    expect(addFamily(cfg0, "B", "s").orbital_config.B).toEqual(["pz", "s"]);
    expect(addFamily(cfg0, "B", "pz")).toBe(cfg0);
    const c = applySuggested(cfg0, { B: ["s"], N: ["s", "d"] });
    expect(c.orbital_config).toEqual({ B: ["pz", "s"], N: ["pz", "s", "d"] });
    expect(c.extra_sites).toEqual(cfg0.extra_sites);
  });
  it("starts the job with the set-up and the fit's Fermi weights", async () => {
    post.mockResolvedValue({ id: "j1" });
    render(<Harness />);
    await userEvent.click(screen.getByRole("button", { name: "Suggest orbitals" }));
    expect(post).toHaveBeenCalledWith("/jobs", expect.objectContaining({ kind: "skfitter.suggest", params: expect.objectContaining({
      cutoff: 0.1, elements: ["B", "N"], opts: { add_weight_at_fermi_bands: true, fermi_weight: 10, fermi_window: 1 } }) }));
    expect(await screen.findByTestId("suggest-table")).toBeInTheDocument();
  });
  it("lists the missing families first and adds them to the set-up", async () => {
    render(<Harness jobId="j1" />);
    const table = screen.getByTestId("suggest-table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("B s");
    expect(rows[0]).toHaveTextContent("55 %");
    expect(rows[0]).toHaveAttribute("data-suggested");
    expect(rows[2]).not.toHaveAttribute("data-suggested");              // N d below the cut-off
    expect(screen.getByText(/Extra sites X s: not atoms/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Add B s" }));
    expect(orbitals()).toEqual({ B: ["pz", "s"], N: ["pz"] });
    expect(screen.getByText(/Made for another orbital set/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Add all by absolute: B s, N s/ }));
    expect(orbitals()).toEqual({ B: ["pz", "s"], N: ["pz", "s"] });
  });
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
describe("suggest orbitals: the cut-off typed as 2.5e-1", () => {
  it("reaches the job as 0.25", async () => {
    post.mockClear();
    post.mockResolvedValue({ id: "j1" });
    render(<Harness />);
    const field = screen.getByRole("textbox", { name: "cut-off" }) as HTMLInputElement;
    await userEvent.clear(field);
    await userEvent.type(field, "2.5e-1");
    expect(field.value).toBe("2.5e-1");
    await userEvent.click(screen.getByRole("button", { name: "Suggest orbitals" }));
    expect(post).toHaveBeenCalledWith("/jobs", expect.objectContaining({ params: expect.objectContaining({ cutoff: 0.25 }) }));
  });
});
