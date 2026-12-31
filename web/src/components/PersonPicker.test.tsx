// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { PersonPicker } from "./PersonPicker";
import { SLOW_TEST } from "../testing";

afterEach(() => vi.unstubAllGlobals());

it("suggests name and e-mail from two letters; picking one sends the e-mail; typing still works", SLOW_TEST, async () => {
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    asked.push(url);
    return new Response(JSON.stringify([{ id: 3, name: "Tima", email: "tima@example.org" }]), { headers: { "Content-Type": "application/json" } });
  }));
  const picked: string[] = [];
  render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
    <PersonPicker url="/classes/k1/ta-candidates" label="Add a TA" onPick={(w) => picked.push(w)} testId="who" /></QueryClientProvider></MantineProvider>);
  await userEvent.type(screen.getByTestId("who"), "t");
  // the debounced lookup's state updates happen while waiting: inside act (Windows printed "not wrapped in act(...)")
  await act(() => new Promise((r) => setTimeout(r, 400)));
  expect(asked).toEqual([]);                                                       // one letter: no lookup
  await userEvent.type(screen.getByTestId("who"), "i");
  await userEvent.click(await screen.findByRole("option", { name: "Tima <tima@example.org>", hidden: true }));
  await waitFor(() => expect(picked.at(-1)).toBe("tima@example.org"));
  await act(() => new Promise((r) => setTimeout(r, 300)));                         // the debounce after the pick settles
  expect(asked[0]).toBe("/api/classes/k1/ta-candidates?q=ti");
});
