// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The public References page (polish-0021, 1): /references opens without signing in, with the same content as the
// page in the app (the modules' papers and the "Software and licences" card), from GET /api/public/references.
import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { App } from "../App";

afterEach(() => { vi.unstubAllGlobals(); window.history.pushState({}, "", "/"); });

const SECTIONS = [
  { key: "skfitter", program: "Tight Binding (Slater-Koster)", references: [
    { number: 1, key: "sk54", citation: "J. C. Slater and G. F. Koster, Phys. Rev. 94, 1498 (1954).", url: "https://doi.org/10.1103/PhysRev.94.1498", tags: [], used_for: ["the two-centre integrals"] }] },
  { key: "negf", program: "NEGF Transport", references: [] },
];

it("shows the references and the software licences without signing in", async () => {
  const calls: { url: string; auth: boolean }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, auth: !!(init?.headers && (init.headers as Record<string, string>).Authorization) });
    if (url.endsWith("/auth/config")) return new Response(JSON.stringify({ mode: "dev" }), { status: 200 });
    if (url.endsWith("/public/references")) return new Response(JSON.stringify(SECTIONS), { status: 200 });
    return new Response("{}", { status: 404 });
  }));
  window.history.pushState({}, "", "/references");
  render(<App />);
  expect(await screen.findByText(/Slater and G. F. Koster/)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Acknowledgements & references" })).toBeInTheDocument();
  expect(screen.getByTestId("references-negf")).toHaveTextContent("No references yet.");
  expect(screen.getByTestId("software-licences")).toHaveTextContent("Quantum ESPRESSO 7.5");
  expect(screen.getByTestId("public-sign-in")).toHaveAttribute("href", "/login");
  expect(screen.getByTestId("public-home")).toHaveAttribute("href", "/about.html");
  expect(screen.queryByRole("button", { name: "Log in" })).toBeNull();          // not the login form
  const refs = calls.filter((c) => c.url.includes("references"));
  expect(refs.map((c) => c.url.replace(/^.*\/api/, ""))).toEqual(["/public/references"]);
  expect(refs.every((c) => !c.auth)).toBe(true);
});
