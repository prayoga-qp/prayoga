// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { NewVersionBanner } from "./NewVersion";

afterEach(() => vi.unstubAllGlobals());
const serve = (answer: unknown, status = 200) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(answer), { status })));

it("an older app than the server's: offers to reload", async () => {
  serve({ build: "2026-12-15T10:00:00Z" });
  render(<MantineProvider><NewVersionBanner build="2026-12-14T09:00:00Z" /></MantineProvider>);
  expect(await screen.findByTestId("new-version")).toHaveTextContent("updated on the server");
});

it("the same build, or no build.json (the development server): nothing", async () => {
  serve({ build: "b1" });
  const { unmount } = render(<MantineProvider><NewVersionBanner build="b1" /></MantineProvider>);
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByTestId("new-version")).toBeNull();
  unmount();
  serve({ detail: "not found" }, 404);
  render(<MantineProvider><NewVersionBanner build="b1" /></MantineProvider>);
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByTestId("new-version")).toBeNull();
});
