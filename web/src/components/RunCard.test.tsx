// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { Job } from "../lib/api";
import { RunCard } from "./RunCard";

const post = vi.fn();
vi.mock("../lib/api", async (orig) => ({ ...(await orig<typeof import("../lib/api")>()), post: (...a: unknown[]) => post(...a) }));

const job = (result: Record<string, unknown>, extra: Record<string, unknown> = {}) =>
  ({ id: "j1", kind: "properties.electronic", status: "succeeded", progress: 1, created_at: "2026-12-11T10:00:00Z",
     params: {}, result, ...extra }) as unknown as Job;

function show(j: Job) {
  render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
    <RunCard job={j} empty={null} exportName="properties.zip" /></QueryClientProvider></MantineProvider>);
}

describe("RunCard downloads", () => {
  it("offers the data and, when the run drew them, the figures", () => {
    show(job({ export_file: "zip1", figures_file: "zip2" }));
    expect(screen.getByRole("button", { name: "Download data (.zip)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download figures (.zip)" })).toBeInTheDocument();
  });
  it("shows only the data for a run without figures (made before them)", () => {
    show(job({ export_file: "zip1" }));
    expect(screen.getByRole("button", { name: "Download data (.zip)" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Download figures (.zip)" })).toBeNull();
  });
  it("offers Make figures on an older run whose stored results allow them, then the figures", async () => {
    post.mockResolvedValueOnce(job({ export_file: "zip1", figures_file: "zip2" }, { figures_possible: false }));
    const qc = new QueryClient();
    const Live = () => <RunCard job={qc.getQueryData<Job>(["job", "j1"]) ?? job({ export_file: "zip1" }, { figures_possible: true })}
      empty={null} exportName="properties.zip" />;
    const { rerender } = render(<MantineProvider><QueryClientProvider client={qc}><Live /></QueryClientProvider></MantineProvider>);
    expect(screen.queryByRole("button", { name: "Download figures (.zip)" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Make figures" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/jobs/j1/figures", {}));
    await waitFor(() => expect(qc.getQueryData<Job>(["job", "j1"])?.result?.figures_file).toBe("zip2"));
    rerender(<MantineProvider><QueryClientProvider client={qc}><Live /></QueryClientProvider></MantineProvider>);
    expect(screen.getByRole("button", { name: "Download figures (.zip)" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Make figures" })).toBeNull();
  });
  it("keeps only Download data when the stored results do not allow figures", () => {
    show(job({ export_file: "zip1" }, { figures_possible: false }));
    expect(screen.queryByRole("button", { name: "Make figures" })).toBeNull();
  });
});
