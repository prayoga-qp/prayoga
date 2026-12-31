// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../../lib/api", async (orig) => ({
  ...(await orig<typeof import("../../lib/api")>()),
  uploadFile: vi.fn(async (_p: string, f: File, onp?: (x: number) => void, opts?: any) => {
    onp?.(1);
    return { id: `file-${f.name}`, purpose: opts?.extra?.purpose };
  }),
}));

import { uploadFile } from "../../lib/api";
import { importedLabel } from "../../lib/wannier";
import { IMPORT_POLL, WannierImportPanel, importWannierRun } from "./ImportPanel";

IMPORT_POLL.ms = 10;            // the job is asked about every 2 s in the app; here at once (the tests took 4 s each)

const RESULT = { seed: "fe", num_wann: 18, spin: "spinor", efermi_eV: 18.0067, model_file: "m1",
  warnings: ["model vs .chk / .eig: the bands differ by up to 3.0 meV at the Wannierisation mesh (accepted between 1 and 50 meV)"],
  imported: { verdict: "warn", band_check: { max_meV: 3.0, k_points: [[0, 0, 0], [0.5, 0, 0]] }, date: "2026-11-21T10:00:00+00:00",
    sources: [{ name: "fe_wannier_export.zip", bytes: 3.3e9, sha256: "ab".repeat(32) }] } };

let serverFiles: any = { enabled: false, files: [] };

function api(final: "succeeded" | "failed") {
  const calls: { method: string; path: string; body: any }[] = [];
  let polls = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url).replace(/^\/api/, "");
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method: init?.method ?? "GET", path, body });
    const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { "Content-Type": "application/json" } });
    if (path === "/wannier/import/project") return json({ id: "p9", name: "Imported Wannier runs", product: "wannier" });
    if (path === "/wannier/import/server-files") return json(serverFiles);
    if (path === "/jobs") return json({ id: "j1", status: "queued" });
    if (path === "/jobs/j1") {
      polls++;
      return json(polls < 2 ? { id: "j1", status: "running", message: "reading and checking the run", progress: 0.3 }
        : final === "succeeded" ? { id: "j1", status: "succeeded", result: RESULT }
        : { id: "j1", status: "failed", error: "Not imported: model vs .chk / .eig: the bands differ by up to 80.0 meV" });
    }
    return json({});
  }));
  return calls;
}

const wrap = (ui: ReactNode) => render(<MantineProvider><QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider></MantineProvider>);

afterEach(() => vi.unstubAllGlobals());

describe("Wannier import", () => {
  it("uploads to the import project with the import purpose, then follows the job", async () => {
    const calls = api("succeeded");
    const stages: string[] = [];
    const job = await importWannierRun([new File(["a"], "fe_wannier_run.zip"), new File(["b"], "fe_postw90_files.zip")],
      { efermi: null }, (s) => stages.push(s), async () => undefined);
    expect(job.status).toBe("succeeded");
    expect(vi.mocked(uploadFile).mock.calls.map((c) => [c[0], (c[1] as File).name, c[3]?.extra])).toEqual([
      ["p9", "fe_wannier_run.zip", { purpose: "wannier_import" }], ["p9", "fe_postw90_files.zip", { purpose: "wannier_import" }]]);
    expect(calls.find((c) => c.path === "/jobs")!.body).toEqual({ kind: "wannier.import", project_id: "p9",
      params: { files: ["file-fe_wannier_run.zip", "file-fe_postw90_files.zip"] } });
    expect(stages).toContain("reading and checking the run");
  });

  it("shows the report with its warnings and the source, then uses the model", async () => {
    api("succeeded");
    const onImported = vi.fn();
    wrap(<WannierImportPanel onImported={onImported} />);
    await userEvent.upload(document.querySelector("input[type=file]") as HTMLInputElement, new File(["x"], "fe_wannier_export.zip"));
    await userEvent.click(screen.getByTestId("import-run"));
    const report = await screen.findByTestId("import-report", {}, { timeout: 8000 });
    expect(report).toHaveTextContent("imported with warnings");
    expect(report).toHaveTextContent("largest difference 3.000 meV");
    expect(report).toHaveTextContent("differ by up to 3.0 meV");
    expect(report).toHaveTextContent(`fe_wannier_export.zip · 3.07 GB · sha256 ${"ab".repeat(32)}`);
    await userEvent.click(screen.getByTestId("use-imported"));
    expect(onImported.mock.calls.at(-1)![0].id).toBe("j1");
  }, 20000);

  it("a refused import says why", async () => {
    api("failed");
    wrap(<WannierImportPanel onImported={vi.fn()} />);
    await userEvent.upload(document.querySelector("input[type=file]") as HTMLInputElement, new File(["x"], "fe_wannier_export.zip"));
    await userEvent.click(screen.getByTestId("import-run"));
    await waitFor(() => expect(screen.getByTestId("import-refused")).toHaveTextContent("80.0 meV"), { timeout: 8000 });
  }, 20000);

  it("administrators can import from the server's folder: no upload, the names in the job", async () => {
    vi.mocked(uploadFile).mockClear();
    serverFiles = { enabled: true, files: [{ name: "o2_v4_wannier_export.zip", bytes: 3.3e9, modified: "2026-11-21T09:00:00+00:00" }] };
    const calls = api("succeeded");
    try {
      wrap(<WannierImportPanel onImported={vi.fn()} />);
      await userEvent.click(await screen.findByText("From the server's folder (administrators)"));
      await userEvent.click(screen.getByTestId("import-server-files"));
      await userEvent.click(await screen.findByText(/o2_v4_wannier_export.zip/));
      await userEvent.click(screen.getByTestId("import-run"));
      await screen.findByTestId("import-report", {}, { timeout: 8000 });
      expect(vi.mocked(uploadFile)).not.toHaveBeenCalled();
      expect(calls.find((c) => c.path === "/jobs")!.body.params).toEqual({ server_files: ["o2_v4_wannier_export.zip"] });
    } finally {
      serverFiles = { enabled: false, files: [] };
    }
  }, 20000);

  it("labels an import by its files and date", () => {
    expect(importedLabel({ sources: [{ name: "a.zip", sha256: "0123456789abcdef".repeat(4) }], date: "2026-11-21T10:00:00Z",
      warnings: [] })).toBe("a.zip (sha256 0123456789ab…) · imported 2026-11-21");
  });
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
describe("Wannier import: E_F typed as -1.25e1", () => {
  it("reaches the import job as -12.5", async () => {
    serverFiles = { enabled: true, files: [{ name: "fe_soc_export.zip", bytes: 1e6, modified: "2026-11-21T09:00:00+00:00" }] };
    const calls = api("succeeded");
    try {
      wrap(<WannierImportPanel onImported={vi.fn()} />);
      await userEvent.click(await screen.findByText("From the server's folder (administrators)"));
      await userEvent.click(screen.getByTestId("import-server-files"));
      await userEvent.click(await screen.findByText(/fe_soc_export.zip/));
      const field = screen.getByRole("textbox", { name: /E_F \(eV\)/ }) as HTMLInputElement;
      await userEvent.type(field, "-1.25e1");
      expect(field.value).toBe("-1.25e1");
      await userEvent.click(screen.getByTestId("import-run"));
      await waitFor(() => expect(calls.some((c) => c.path === "/jobs")).toBe(true), { timeout: 8000 });
      expect(calls.find((c) => c.path === "/jobs")!.body.params).toEqual({ server_files: ["fe_soc_export.zip"], efermi: -12.5 });
    } finally {
      serverFiles = { enabled: false, files: [] };
    }
  }, 20000);
});
