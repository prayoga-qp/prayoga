// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "Structure file" in the DFT module: open a file, read on the server into a complete recipe, the summary of what was
// found, and a change of the cell reads the file again.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { callsTo, findCall } from "../../testing/calls";
import { StructureImport } from "./StructureTools";

const INFO = { format: "cif", filename: "CeO2.cif", formula: "CeO2", spacegroup: { symbol: "Fm-3m", number: 225 }, cell: "primitive",
  atoms: { file: 12, primitive: 3, conventional: 12, used: 3 }, abc: [3.826, 3.826, 3.826], angles: [60, 60, 60], vacuum_axes: [],
  vacuum_gap: null, dimensionality: "3D", path_labels: ["G", "X", "W", "K", "G", "L"], kmesh: [11, 11, 11], missing_pseudos: [],
  warnings: [], notes: ["Ce can carry magnetic moments: if the material is magnetic, set the spin"] };

function setup() {
  const calls: any[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ path: url.replace(/^\/api/, ""), body });
    const info = { ...INFO, cell: body?.cell ?? "primitive", atoms: { ...INFO.atoms, used: body?.cell === "conventional" ? 12 : 3 } };
    return new Response(JSON.stringify({ recipe: { name: "CeO2 (Fm-3m)", cell: body?.cell }, yaml: "", info }),
      { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  const onLoad = vi.fn();
  const onError = vi.fn();
  render(
    <MantineProvider>
      <QueryClientProvider client={new QueryClient()}>
        <StructureImport saved={undefined} onLoad={onLoad} onError={onError} />
      </QueryClientProvider>
    </MantineProvider>,
  );
  return { calls, onLoad, onError };
}

afterEach(() => vi.unstubAllGlobals());

describe("DFT module: structure file", () => {
  it("reads a file into a recipe, shows what was found, and reads it again for another cell", async () => {
    const { calls, onLoad } = setup();
    const cif = "data_CeO2\n_cell_length_a 5.41\n";
    const input = document.querySelector("input[type=file]") as HTMLInputElement;
    await userEvent.upload(input, new File([cif], "CeO2.cif", { type: "chemical/x-cif" }));
    await waitFor(() => expect(onLoad).toHaveBeenCalledTimes(1));
    expect(callsTo(calls, { path: "/dft/structure/read" })[0]).toEqual({ path: "/dft/structure/read",
      body: { text: cif, filename: "CeO2.cif", cell: "primitive", scale: 1, vacuum: null, spin: "none", source: "" } });
    const [, file] = onLoad.mock.calls[0];
    expect(file).toMatchObject({ name: "CeO2.cif", text: cif, options: { cell: "primitive", scale: 1, vacuum: null } });
    const summary = await screen.findByTestId("structure-summary");
    expect(summary).toHaveTextContent("CeO2");
    expect(summary).toHaveTextContent("Fm-3m (225)");
    expect(summary).toHaveTextContent("3 atoms in the standard primitive cell");
    expect(summary).toHaveTextContent("Band path G – X – W – K – G – L");
    expect(summary).toHaveTextContent("set the spin");
    expect(screen.queryByLabelText(/sets the vacuum/)).toBeNull();                       // 3D: no vacuum field
    await userEvent.click(screen.getByText("Conventional (12)"));
    // the request by its content (under load the order of requests is not guaranteed), then the last load
    await findCall(calls, { path: "/dft/structure/read", body: { cell: "conventional" } });
    await waitFor(() => expect(onLoad.mock.calls.at(-1)![0].cell).toBe("conventional"), { timeout: 5000 });
    expect(await screen.findByText(/12 atoms in the standard conventional cell/)).toBeInTheDocument();
    // the file is read once for the primitive cell: the options a new file gets do not trigger a second read
    expect(callsTo(calls, { body: { cell: "primitive" } })).toHaveLength(1);
  });
});
