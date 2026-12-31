// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { ApiError } from "../lib/api";
import { ErrorBox } from "./Errors";

function wrap(ui: ReactNode) {
  const qc = new QueryClient();
  qc.setQueryData(["registry"], {
    limits: [{ key: "skfitter.differential_evolution", label: "Differential evolution fits", kind: "bool", unit: "", help: "",
      choices: [], product: "skfitter", fallback: false, plans: { base: false, advanced: true } }],
    products: [], job_kinds: [],
  });
  return render(<MantineProvider><QueryClientProvider client={qc}>{ui}</QueryClientProvider></MantineProvider>);
}

describe("ErrorBox", () => {
  it("offers Request access for a plan limit", async () => {
    const err = new ApiError(403, { detail: "Differential evolution fits is not included in your plan.",
      limit: "skfitter.differential_evolution", allowed: false, requested: true });
    wrap(<ErrorBox error={err} />);
    expect(screen.getByText("Not included in your plan")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Request access" }));
    expect(await screen.findByText("Differential evolution fits")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send request" })).toBeInTheDocument();
  });

  it("shows other errors plainly", () => {
    wrap(<ErrorBox error={new ApiError(500, { detail: "Server error" })} />);
    expect(screen.getByText("Server error")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Request access" })).toBeNull();
  });

  it("renders nothing without an error", () => {
    wrap(<ErrorBox error={null} />);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
