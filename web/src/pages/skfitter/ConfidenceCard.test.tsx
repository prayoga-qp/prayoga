// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phase C3: the confidence card - grades, lines, the request, and the hand-off warning (never a block).
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { Job } from "../../lib/api";
import { confidenceWarning, metricLine, type ConfidenceResult } from "../../lib/skfitter";
import { ConfidenceCard } from "./ConfidenceCard";

const result: ConfidenceResult = {
  metrics: { M1: { title: "bands at unseen off-path k-points", grade: "red" }, M2: { title: "gaps near E_F", grade: "n/a" },
    M3: { title: "orbital character near E_F", grade: "green" }, M4: { title: "basis completeness near E_F", grade: "amber" },
    M7: { title: "conditioning (non-orthogonal model)", grade: "red" } },
  overall: "red", limited_by: ["M1"], flags: ["M4", "M7"], notes: ["No small gaps."], window_eV: 0.5, energy_window_eV: [-0.5, 5.12],
  window_reference: "band edges", off_path: { given: true, fitted: true, held_out: 8 }, param_file: "pf1",
  lines: ["Window: -0.50 ... +5.12 eV", "M1 bands, unseen off-path k (8): RMSE in the window 542.2 meV vs path 305.2 meV (x1.78)   [red]",
    "M2 gaps near E_F:    [n/a]", "M3 orbital character by orbital groups: path: median 0.03   [green]",
    "M4 DFT weight on families the model lacks: path: 3.4%   [amber]", "M7 smallest eigenvalue of S: path 0.345   [red]",
    "Overall (worst of M1-M3): RED, limited by M1"],
};
const post = vi.fn();
vi.mock("../../lib/api", async (orig) => ({ ...(await orig<typeof import("../../lib/api")>()), post: (...a: unknown[]) => post(...a) }));
const fit = { id: "f1", status: "succeeded", params: { dft: { code: "espresso" }, elements: ["B", "N"], cfg: { orbital_config: {} }, seed: "hbn" },
  result: { param_file: "pf1" } } as unknown as Job;
const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}><MantineProvider>{ui}</MantineProvider></QueryClientProvider>);

describe("confidence card", () => {
  it("helpers: metric lines and the hand-off warning", () => {
    expect(metricLine(result, "M1")).toBe("bands, unseen off-path k (8): RMSE in the window 542.2 meV vs path 305.2 meV (x1.78)");
    expect(metricLine(result, "M2")).toBe("gaps near E_F:");
    expect(confidenceWarning(result)).toMatch(/^Confidence RED, limited by M1: Berry-phase .* You can still use it\.$/);
    expect(confidenceWarning({ ...result, overall: "green", limited_by: [] })).toBe("");
    expect(confidenceWarning(undefined)).toBe("");
  });
  it("asks for the checks of the saved fit", async () => {
    post.mockResolvedValue({ id: "c1" });
    const onJob = vi.fn();
    wrap(<ConfidenceCard projectId="p" fitJob={fit} job={undefined} onJob={onJob} />);
    await userEvent.click(screen.getByRole("button", { name: "Check confidence" }));
    expect(post).toHaveBeenCalledWith("/jobs", { kind: "skfitter.confidence", project_id: "p", params: {
      dft: { code: "espresso" }, elements: ["B", "N"], cfg: { orbital_config: {} }, seed: "hbn", param_file: "pf1", window: 0.5 } });
    expect(onJob).toHaveBeenCalledWith("c1");
  });
  it("shows the grades and lines", () => {
    wrap(<ConfidenceCard projectId="p" fitJob={fit} job={{ id: "c1", status: "succeeded", result } as unknown as Job} onJob={() => {}} />);
    const rows = within(screen.getByTestId("confidence-table")).getAllByRole("row");
    expect(rows.map((r) => r.querySelector("[data-grade]")?.getAttribute("data-grade"))).toEqual(["red", "n/a", "green", "amber", "red"]);
    expect(rows[0]).toHaveTextContent("RMSE in the window 542.2 meV");
    expect(screen.getByText(/Overall \(worst of M1-M3\)/)).toHaveTextContent("RED, limited by M1; flags: M4, M7");
    expect(screen.getByText(/off-path run fitted, 8 held out/)).toBeInTheDocument();
    expect(screen.getByText("No small gaps.")).toBeInTheDocument();
    expect(screen.queryByText(/Made for an earlier fit/)).toBeNull();
  });
  it("a failed check shows the server's reason; the button and the hand-off stay usable", () => {
    const error = "SKFitter 1.1.4's confidence checks stopped on this fit (IndexError: index 38 is out of bounds). The fit "
      + "itself, its export and the hand-off to Properties / NEGF are not affected; only the grades are missing.";
    wrap(<ConfidenceCard projectId="p" fitJob={fit} job={{ id: "c1", status: "failed", error } as unknown as Job} onJob={() => {}} />);
    expect(screen.getByText(/confidence checks stopped on this fit/)).toHaveTextContent("not affected");
    expect(screen.getByRole("button", { name: "Check confidence" })).toBeEnabled();
    expect(screen.queryByTestId("confidence-table")).toBeNull();
    expect(confidenceWarning(undefined)).toBe("");                       // a failed job gives no hand-off warning
  });
});
