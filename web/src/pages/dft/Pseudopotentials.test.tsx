// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The protocol and library choice (the server applies them to the recipe) and the project's own UPF files.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { findCall } from "../../testing/calls";
import { vi } from "vitest";
import type { QeStatus } from "../../lib/qe";
import { ProtocolBar, UserPseudos } from "./Pseudopotentials";

const uploaded: File[] = [];
vi.mock("../../lib/api", async (orig) => {
  const mod = await orig<typeof import("../../lib/api")>();
  return { ...mod, uploadFile: vi.fn(async (_pid: string, f: File) => { uploaded.push(f); return { id: "f9", name: f.name }; }) };
});

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
function stub(calls: Call[], handle: (c: Call) => Response | null) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    return handle(c) ?? json({ detail: "not found" }, 404);
  }));
}
const wrap = (ui: React.ReactNode) => render(
  <MantineProvider><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider></MantineProvider>);
afterEach(() => { vi.unstubAllGlobals(); uploaded.length = 0; });

const lib = (name: string, relativistic = "scalar") => ({ name, description: `${name} files.`, family: name, functional: "PBE", relativistic,
  accuracy: "", url: "https://example.org", licence: "", citation: "A. Author (2018)", elements: 80, files: 80, levels: [] });
const STATUS = {
  protocols: [{ id: "fast", label: "Fast", about: "a first look", library: "SSSP 1.3.0 PBE efficiency" },
    { id: "balanced", label: "Balanced", about: "band structures for fitting", library: "SSSP 1.3.0 PBE efficiency" },
    { id: "precise", label: "Precise", about: "careful results", library: "SSSP 1.3.0 PBE precision" }],
  libraries: [lib("SSSP 1.3.0 PBE efficiency"), lib("SSSP 1.3.0 PBE precision"), lib("PseudoDojo 0.4 PBE FR standard", "full")],
} as unknown as QeStatus;

describe("DFT module: protocols and libraries", () => {
  it("a protocol, then a library: the server applies them to the recipe", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => c.path === "/dft/protocol" ? json({ recipe: { ...c.body.recipe, protocol: { name: c.body.protocol,
      library: c.body.library ?? "SSSP 1.3.0 PBE precision" } }, yaml: "", notes: ["Ce: not in the library; another file is used"] }) : null);
    const onChange = vi.fn();
    const recipe = { name: "CeO2", species: { Ce: { pseudo: "a.UPF" } } };
    const { rerender } = wrap(<ProtocolBar recipe={recipe} status={STATUS} onChange={onChange} />);
    expect(screen.getByText(/Choose a protocol to set the pseudopotentials/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("Precise"));
    await waitFor(() => expect(onChange).toHaveBeenCalledTimes(1));
    expect((await findCall(calls, { path: "/dft/protocol", body: { protocol: "precise" } })).body)
      .toEqual({ recipe, protocol: "precise", library: null });
    expect(await screen.findByTestId("qe-protocol-notes")).toHaveTextContent("Ce: not in the library");
    const made = onChange.mock.calls.at(-1)![0];
    rerender(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <ProtocolBar recipe={made} status={STATUS} onChange={onChange} /></QueryClientProvider></MantineProvider>);
    expect(screen.getByRole("textbox", { name: "Library" })).toHaveValue("SSSP 1.3.0 PBE precision");
    expect(screen.getByText(/careful results/)).toHaveTextContent("cite: A. Author (2018)");
    await userEvent.click(screen.getByRole("textbox", { name: "Library" }));
    await userEvent.click(screen.getByRole("option", { name: "PseudoDojo 0.4 PBE FR standard (spin-orbit)", hidden: true }));
    await findCall(calls, { path: "/dft/protocol", body: { protocol: "precise", library: "PseudoDojo 0.4 PBE FR standard" } });
    await waitFor(() => expect(onChange).toHaveBeenCalledTimes(2));
    // the protocol's own library follows the protocol; a library the user chose stays
    const dojo = onChange.mock.calls.at(-1)![0];
    rerender(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <ProtocolBar recipe={dojo} status={STATUS} onChange={onChange} /></QueryClientProvider></MantineProvider>);
    await userEvent.click(screen.getByText("Fast"));
    await findCall(calls, { path: "/dft/protocol", body: { protocol: "fast", library: "PseudoDojo 0.4 PBE FR standard" } });
    rerender(<MantineProvider><QueryClientProvider client={new QueryClient()}>
      <ProtocolBar recipe={made} status={STATUS} onChange={onChange} /></QueryClientProvider></MantineProvider>);
    await userEvent.click(screen.getByText("Balanced"));
    await findCall(calls, { path: "/dft/protocol", body: { protocol: "balanced", library: null } });
  });

  it("nothing to choose when the server has no protocols", () => {
    stub([], () => null);
    wrap(<ProtocolBar recipe={{}} status={{} as QeStatus} onChange={vi.fn()} />);
    expect(screen.queryByTestId("qe-protocol")).toBeNull();
  });
});

describe("DFT module: your own pseudopotentials", () => {
  it("lists them with what they are or why not, uploads, refuses a wrong name, deletes", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/projects/d1/pseudos") return json([
        { file_id: "f1", name: "Bi.mine.upf", size: 1000, problem: null, element: "Bi", pseudo_type: "NC", relativistic: "full",
          functional: "PBE", z_valence: 15, orbitals: "6S 6P" },
        { file_id: "f2", name: "Junk.upf", size: 10, problem: "not a readable UPF file" }]);
      if (c.path === "/files/f2" && c.method === "DELETE") return json({ ok: true });
      return null;
    });
    wrap(<UserPseudos projectId="d1" />);
    const box = await screen.findByTestId("user-pseudos");
    expect(await screen.findByText("Bi · NC · full-relativistic · PBE · Z = 15 · 6S 6P")).toBeInTheDocument();
    expect(box).toHaveTextContent("not a readable UPF file");
    const input = box.querySelector("input[type=file]") as HTMLInputElement;
    await userEvent.upload(input, new File(["<UPF/>"], "Se.mine.UPF"));
    await waitFor(() => expect(uploaded.map((f) => f.name)).toEqual(["Se.mine.UPF"]));
    await userEvent.upload(input, new File(["x"], "my file.upf"), { applyAccept: false });
    expect(await screen.findByText(/a pseudopotential's name is letters/)).toBeInTheDocument();
    expect(uploaded).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "delete Junk.upf" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/files/f2")).toBe(true));
  });
});
