// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The physics tabs of the DFT module: magnetic orders and moments, supercells, DFT+U, the band-path editor.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { findCall, findCalls } from "../../testing/calls";
import { vi } from "vitest";
import { parseKpointList, pathRows, siteMoments, spreadPoints, withHubbard } from "../../lib/qe";
import { HubbardPanel, MagnetismPanel, PathEditor } from "./PhysicsTools";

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
afterEach(() => vi.unstubAllGlobals());

const RECIPE = {
  name: "toy", spin: "none",
  structure: { lattice: { ibrav: 0, vectors: [[6, 0, 0], [0, 3, 0], [0, 0, 6]] }, positions: "crystal",
    atoms: [["Mn", 0, 0, 0], ["Mn", 0.5, 0, 0], ["O", 0.25, 0.5, 0.5], ["O", 0.75, 0.5, 0.5]] },
  species: { Mn: { pseudo: "Mn.upf" }, O: { pseudo: "O.upf" } },
  bands: { nbnd: "auto", path: { units: "crystal_b", points: [[0, 0, 0, 20, "G"], [0.5, 0, 0, 20, "X"], [0.5, 0.5, 0, 1, "M"]] } },
};

describe("lib: physics helpers", () => {
  it("moments from the species, DFT+U, the path's rows and points shared by length", () => {
    const r = { ...RECIPE, species: { Mn1: { starting_magnetization: 0.5 }, Mn2: { starting_magnetization: -0.5, angle1: 90 }, O: {} },
      structure: { ...RECIPE.structure, atoms: [["Mn1", 0, 0, 0], ["Mn2", 0.5, 0, 0], ["O", 0.25, 0.5, 0.5]] } };
    expect(siteMoments(r)).toEqual([{ m: 0.5, theta: null, phi: null }, { m: -0.5, theta: 90, phi: null }, { m: 0, theta: null, phi: null }]);
    expect(withHubbard(RECIPE, "ortho-atomic", { "Mn-3d": 3.9, "O-2p": null }).hubbard).toEqual({ projector: "ortho-atomic", u: { "Mn-3d": 3.9 } });
    expect("hubbard" in withHubbard({ ...RECIPE, hubbard: { u: { "Mn-3d": 1 } } }, "atomic", { "Mn-3d": 0 })).toBe(false);
    const rows = pathRows(RECIPE);
    expect(rows[1]).toEqual({ k: [0.5, 0, 0], n: 20, label: "X" });
    const rec = [[2 * Math.PI / 6, 0, 0], [0, 2 * Math.PI / 3, 0], [0, 0, 2 * Math.PI / 6]];
    const spread = spreadPoints(rows, rec, 90);                     // G-X is half as long as X-M: 30 and 60
    expect(spread.map((r) => r.n)).toEqual([30, 60, 1]);
    expect(pathRows({ bands: { path: { units: "tpiba_b", points: [] } } })).toEqual([]);
  });
});

describe("DFT module: magnetism", () => {
  it("finds the orders, uses one, edits a moment, makes supercells", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/edit/orders") return json({ sites: [0, 1], notes: [], orders: [
        { name: "Ferromagnetic", kind: "FM", signs: [1, 1], moments: [0.5, 0.5, 0, 0], spacegroup: "Pmmm" },
        { name: "Antiferromagnetic 1", kind: "AFM", signs: [1, -1], moments: [0.5, -0.5, 0, 0], spacegroup: "Pmma" }] });
      if (c.path === "/dft/edit/moments") return json({ recipe: { ...RECIPE, spin: "collinear", tag: c.body.moments }, moments: [],
        notes: ["spin set to collinear (magnetic)"] });
      if (c.path === "/dft/edit/supercell") return json({ recipe: { ...RECIPE, name: "toy (2x1x1 supercell)" }, notes: ["2x1x1 supercell: 8 atoms"] });
      return null;
    });
    const onChange = vi.fn();
    wrap(<MagnetismPanel recipe={RECIPE} onChange={onChange} />);
    expect(screen.getByRole("textbox", { name: "Magnetic elements" }).closest("div")!.parentElement!).toHaveTextContent("Mn");
    await userEvent.click(screen.getByRole("button", { name: "Find the magnetic orders" }));
    const orders = await screen.findByTestId("magnetic-orders");
    expect((await findCall(calls, { path: "/dft/edit/orders" })).body).toMatchObject({ elements: ["Mn"], magnitude: 0.5 });
    expect(orders).toHaveTextContent("↑↓");
    await userEvent.click(within(orders).getByRole("button", { name: "use Antiferromagnetic 1" }));
    await waitFor(() => expect(onChange).toHaveBeenCalledTimes(1));
    await findCall(calls, { path: "/dft/edit/moments", body: { moments: [0.5, -0.5, 0, 0] } });
    expect(await screen.findByText("spin set to collinear (magnetic)")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("textbox", { name: "moment of atom 3" }), { target: { value: "0.2" } });
    await userEvent.click(screen.getByRole("button", { name: "Apply these moments" }));
    await waitFor(() => expect(onChange).toHaveBeenCalledTimes(2));
    const moments = await findCalls(calls, { path: "/dft/edit/moments" }, 2);
    expect(moments.at(-1)!.body.moments.map((m: any) => m.m)).toEqual([0, 0, 0.2, 0]);

    await userEvent.click(screen.getByRole("button", { name: "Make a supercell" }));
    await waitFor(() => expect(onChange).toHaveBeenCalledTimes(3));
    await findCall(calls, { path: "/dft/edit/supercell", body: { matrix: [2, 1, 1] } });
    await userEvent.click(screen.getByRole("button", { name: "√2 × √2 cell" }));
    await findCall(calls, { path: "/dft/edit/supercell", body: { matrix: [[1, 1, 0], [-1, 1, 0], [0, 0, 1]] } });
  });
});

describe("DFT module: DFT+U", () => {
  it("a U per species, the suggestion, the projector", async () => {
    stub([], (c) => (c.path === "/dft/edit/hubbard" ? json({ species: [
      { species: "Mn", element: "Mn", manifold: "3d", u: null, suggested: 3.9, source: "Materials Project (oxides)" }] }) : null));
    const onChange = vi.fn();
    wrap(<HubbardPanel recipe={RECIPE} onChange={onChange} />);
    expect(await screen.findByText(/3.9 eV/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Use" }));
    expect(onChange.mock.calls[0][0].hubbard).toEqual({ projector: "ortho-atomic", u: { "Mn-3d": 3.9 } });
    fireEvent.change(screen.getByRole("textbox", { name: "U of Mn-3d" }), { target: { value: "5" } });
    expect(onChange.mock.calls.at(-1)![0].hubbard.u).toEqual({ "Mn-3d": 5 });
  });

  it("DFT+U+V: the V rules with their atom pairs, a U on O 2p, add / edit / remove; U edits keep the rules", async () => {
    const calls: Call[] = [];
    stub(calls, (c) => {
      if (c.path === "/dft/edit/hubbard") return json({ species: [
        { species: "Mn", element: "Mn", manifold: "3d", u: 3.9, suggested: 3.9, source: "Materials Project (oxides)" }] });
      if (c.path === "/dft/edit/hubbard_v") return json({ issues: [], rules: [
        { pairs: 8, distances: [1.5], error: null }, { pairs: 0, distances: [], error: "no pair; the nearest is 1.500 A" }] });
      return null;
    });
    const v = [{ pair: ["Mn-3d", "O-2p"], shell: 1, value: 1.2 }, { pair: ["Mn-3d", "O-2p"], cutoff: 1.0, value: 0.5 }];
    const recipe = { ...RECIPE, hubbard: { projector: "ortho-atomic", u: { "Mn-3d": 3.9, "O-2p": 2.5 }, v, source: "a paper" } };
    const onChange = vi.fn();
    wrap(<HubbardPanel recipe={recipe} onChange={onChange} />);
    await waitFor(() => expect(screen.getByTestId("hubbard-v-pairs-0")).toHaveTextContent(/8 at 1.500 Å/));
    expect(screen.getByTestId("hubbard-v-pairs-1")).toHaveTextContent("no pair; the nearest is 1.500 A");
    expect(screen.getByTestId("hubbard-extra-u")).toHaveTextContent("O");           // U on O 2p, not in the suggestions
    expect(screen.getByText("Values from: a paper")).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/dft/edit/hubbard_v")!.body.recipe.hubbard.v).toEqual(v);
    fireEvent.change(screen.getByRole("textbox", { name: "U of Mn-3d" }), { target: { value: "5" } });
    expect(onChange.mock.calls.at(-1)![0].hubbard).toEqual({ projector: "ortho-atomic", u: { "Mn-3d": 5, "O-2p": 2.5 }, v,
      source: "a paper" });                                                       // a U edit keeps the V rules
    fireEvent.change(screen.getByRole("textbox", { name: "V rule 1: V" }), { target: { value: "3.15" } });
    expect(onChange.mock.calls.at(-1)![0].hubbard.v[0]).toEqual({ pair: ["Mn-3d", "O-2p"], shell: 1, value: 3.15 });
    await userEvent.click(screen.getAllByRole("button", { name: "Remove" })[1]);
    expect(onChange.mock.calls.at(-1)![0].hubbard.v).toEqual([v[0]]);
    await userEvent.click(screen.getByTestId("hubbard-add-v"));
    expect(onChange.mock.calls.at(-1)![0].hubbard.v.at(-1)).toEqual({ pair: ["Mn-3d", "O-2p"], shell: 1, value: 1 });
    await userEvent.click(screen.getByRole("button", { name: "No DFT+U" }));
    expect("hubbard" in onChange.mock.calls.at(-1)![0]).toBe(false);
    expect(withHubbard(recipe, "atomic", {}).hubbard).toEqual({ projector: "atomic", u: {}, v, source: "a paper" });  // V alone stays
  });
});

describe("lib: k-point lists from a file", () => {
  it("plain lines, labels, comments, a QE card, recipe rows; refuses cartesian units", () => {
    const plain = parseKpointList("# off-path points\n0 0.083333 0.25 K1\n0.5,0,0,X\n0 0 0 ! G\n\nnot a point\n0.1 0.2 -0.5\n");
    expect(plain.rows).toEqual([{ k: [0, 0.083333, 0.25], n: 1, label: "K1" }, { k: [0.5, 0, 0], n: 1, label: "X" },
      { k: [0, 0, 0], n: 1, label: "G" }, { k: [0.1, 0.2, -0.5], n: 1, label: "P4" }]);
    expect(plain.skipped).toBe(1);
    const card = parseKpointList("K_POINTS crystal_b\n3\n0 0 0 20 G\n0.5 0 0 10 M\n0.333 0.333 0 1 K\nATOMIC_SPECIES\n");
    expect(card.kept_counts).toBe(true);
    expect(card.rows.map((r) => [r.n, r.label])).toEqual([[20, "G"], [10, "M"], [1, "K"]]);
    const weights = parseKpointList("K_POINTS {crystal}\n2\n0 0 0 0.5\n0.5 0.5 0 0.5\n");
    expect(weights.rows.map((r) => r.n)).toEqual([1, 1]);                       // a weight is not a count
    const yaml = parseKpointList("    - [0, 0.083333, 0.25, 1, K1]\n    - [0.083333, -0.083333, -0.25, 1, C2]\n");
    expect(yaml.rows.map((r) => r.label)).toEqual(["K1", "C2"]);
    expect(() => parseKpointList("K_POINTS tpiba\n1\n0 0 0 1\n")).toThrow(/crystal/);
    expect(() => parseKpointList("hello\n")).toThrow(/no k-points/);
  });
});

describe("DFT module: band path", () => {
  it("nodes from the special points, jumps, order, the standard path, points by length", async () => {
    stub([], (c) => (c.path === "/dft/edit/kpoints" ? json({ dimensionality: "3D",
      points: [{ label: "G", k: [0, 0, 0], in_plane: true }, { label: "Y", k: [0, 0.5, 0], in_plane: true }, { label: "X", k: [0.5, 0, 0], in_plane: true }],
      standard: [[0, 0, 0, 30, "G"], [0, 0.5, 0, 1, "Y"]], reciprocal: [[1.047, 0, 0], [0, 2.094, 0], [0, 0, 1.047]] }) : null));
    const onChange = vi.fn();
    wrap(<PathEditor recipe={RECIPE} onChange={onChange} />);
    expect(screen.getByText("41 k-points on the path")).toBeInTheDocument();
    const node3 = screen.getByRole("textbox", { name: "label of node 3" });
    await userEvent.click(node3);
    const list = await waitFor(() => document.getElementById(node3.getAttribute("aria-controls")!)!);
    await userEvent.click(within(list).getByRole("option", { name: /^Y /, hidden: true }));
    expect(onChange.mock.calls.at(-1)![0].bands.path.points[2]).toEqual([0, 0.5, 0, 1, "Y"]);
    await userEvent.click(screen.getByRole("checkbox", { name: "jump after node 1" }));
    expect(onChange.mock.calls.at(-1)![0].bands.path.points[0][3]).toBe(1);
    await userEvent.click(screen.getByRole("button", { name: "move node 2 up" }));
    expect(onChange.mock.calls.at(-1)![0].bands.path.points.map((p: any[]) => p[4])).toEqual(["X", "G", "M"]);
    await userEvent.click(screen.getByRole("button", { name: "Standard path" }));
    expect(onChange.mock.calls.at(-1)![0].bands.path.points).toEqual([[0, 0, 0, 30, "G"], [0, 0.5, 0, 1, "Y"]]);
    await userEvent.click(screen.getByRole("button", { name: "Share them by length" }));
    expect(onChange.mock.calls.at(-1)![0].bands.path.points.map((p: any[]) => p[3])).toEqual([50, 100, 1]);
  });
});
