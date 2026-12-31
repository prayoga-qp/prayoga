// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { EdgesOverlay } from "./EdgesOverlay";

vi.mock("../../components/Plot", () => ({ Plot: () => null }));

const R = { calculation: "cb_map", mode: "field", variable: "angle", unit: "deg", label: "θ (°) in the XY plane, |B| = 0.9 T",
  X: [0, 90, 180], V: [-0.5, 0, 0.5], G: [[1, 0, 1], [1, 0, 1], [1, 0, 1]], G_T: [[1, 0, 1], [1, 0, 1], [1, 0, 1]], temperature_K: 0.1 };
const FILE = JSON.stringify({ panels: { Bz: { X: [0], upper: [0.6], lower: [-0.6] }, XY: { X: [0, 90], upper: [0.2, 0.1], lower: [-0.2, -0.1], bias_offset_mV: 0.05 } } });

describe("Measured edges tab (SC5)", () => {
  beforeEach(() => localStorage.clear());

  it("uploads edges, picks the matching panel and keeps them for the project", async () => {
    const view = render(<MantineProvider><EdgesOverlay r={R} projectId="p1" /></MantineProvider>);
    const input = view.container.querySelector("input[type=file]") as HTMLInputElement;
    await userEvent.upload(input, new File([FILE], "set1_edges.json", { type: "application/json" }));
    await waitFor(() => expect(screen.getByText(/set1_edges.json: 2 panels/)).toBeInTheDocument());
    expect((screen.getByTestId("edges-panel") as HTMLInputElement).value).toContain("XY");
    expect((screen.getByTestId("edges-offset") as HTMLInputElement).value).toBe("0.05");
    expect(JSON.parse(localStorage.getItem("prayoga.edges.p1")!).name).toBe("set1_edges.json");
    view.unmount();
    render(<MantineProvider><EdgesOverlay r={R} projectId="p1" /></MantineProvider>);       // another view of the project
    expect(screen.getByText(/set1_edges.json: 2 panels/)).toBeInTheDocument();
  });

  it("reports a bad file", async () => {
    const view = render(<MantineProvider><EdgesOverlay r={R} projectId="p2" /></MantineProvider>);
    const input = view.container.querySelector("input[type=file]") as HTMLInputElement;
    await userEvent.upload(input, new File(["a,b,c\n1,2,3"], "bad.csv", { type: "text/csv" }));
    await waitFor(() => expect(screen.getByText(/columns X, upper, lower/)).toBeInTheDocument());
  });
});
