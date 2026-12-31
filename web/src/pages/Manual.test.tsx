// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The manual (groups G10): every guide page renders (no code fences, comments or link syntax left over), every link
// between guide pages lands on a page and an anchor that exist, the guides' images come from the app's files, and
// /manual and /manual/<page> open without signing in.
import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { App } from "../App";
import { Markdown, parseMarkdown, slugOf } from "../components/Markdown";
import { MANUAL_ORDER, MANUAL_SECTIONS, manualImage, manualLink, manualPages, splitTitle } from "./Manual";

afterEach(() => { vi.unstubAllGlobals(); window.history.pushState({}, "", "/"); });

async function texts(): Promise<Record<string, string>> {
  const out: Record<string, string> = {};
  for (const p of manualPages()) out[p.slug] = await p.load();
  return out;
}

it("has every user guide, each with a title", async () => {
  const all = await texts();
  for (const s of ["getting_started", "skfitter", "admin", "classes", "install", "packages", "dft", "negf", "properties",
    "recipes", "sharing", "wannier"]) {
    expect(all[s], s).toBeTruthy();
    expect(splitTitle(all[s])[0], s).not.toBe("");
  }
});

it("renders every page: no code fences, HTML comments or link syntax left; images from the app's files", async () => {
  const all = await texts();
  for (const [slug, text] of Object.entries(all)) {
    const { unmount, container } = render(<MantineProvider><MemoryRouter>
      <Markdown source={splitTitle(text)[1]} ids resolve={manualLink(slug, Object.keys(all))} image={manualImage} />
    </MemoryRouter></MantineProvider>);
    const shown = container.textContent ?? "";
    expect(shown, slug).not.toContain("```");
    expect(shown, slug).not.toContain("<!--");
    expect(shown, slug).not.toMatch(/\]\((?:[^)\s]+)\)/);
    expect(shown, slug).not.toContain("<img");
    container.querySelectorAll("img").forEach((img) => expect(img.getAttribute("src"), slug).toMatch(/^\/[a-z]/));
    unmount();
  }
});

it("every link between guide pages lands on a page and an anchor that exist", async () => {
  const all = await texts();
  const anchors = Object.fromEntries(Object.entries(all).map(([s, t]) => [s, new Set(parseMarkdown(t)
    .filter((b) => b.kind === "h").map((b) => slugOf((b as { text: string }).text)))]));
  const bad: string[] = [];
  let checked = 0;
  for (const [slug, text] of Object.entries(all)) {
    for (const m of text.matchAll(/\]\(([A-Za-z0-9_-]+\.md)?(#[^)\s]+)?\)/g)) {
      if (!m[1] && !m[2]) continue;
      const target = m[1] ? m[1].replace(/\.md$/, "").toLowerCase() : slug;
      checked++;
      if (!all[target]) { bad.push(`${slug}: ${m[0]} (no page)`); continue; }
      if (m[2] && !anchors[target].has(decodeURIComponent(m[2].slice(1)))) bad.push(`${slug}: ${m[0]} (no anchor)`);
    }
  }
  expect(checked).toBeGreaterThan(5);
  expect(bad).toEqual([]);
});

it("the index: Getting started first, the modules in workflow order, then the rest; Recipes links its sections", async () => {
  const all = await texts();
  expect(manualPages().map((p) => p.slug)).toEqual(MANUAL_ORDER);               // every page has its place
  const anchors = new Set(parseMarkdown(all.recipes).filter((b) => b.kind === "h").map((b) => slugOf((b as { text: string }).text)));
  for (const [, a] of MANUAL_SECTIONS.recipes) expect(anchors.has(a), a).toBe(true);
  expect(MANUAL_SECTIONS.recipes.map(([l]) => l)).toContain("SKFitter");
});

it("links: guide pages stay in the app, the repository's other docs are text, outside links as they are", () => {
  const r = manualLink("classes", ["classes", "admin"]);
  expect(r("ADMIN.md#classes")).toEqual({ to: "/manual/admin#classes", internal: true });
  expect(r("#roles")).toEqual({ to: "/manual/classes#roles", internal: true });
  expect(r("../QE_SERVER.md")).toBeNull();
  expect(r("https://example.org/x")).toEqual({ to: "https://example.org/x" });
  expect(manualImage("../../web/public/about/logo-nqm.png")).toBe("/about/logo-nqm.png");
  expect(manualImage("../images/x.png")).toBeNull();
});

it("opens without signing in: the index and a page, in the public frame", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) =>
    url.endsWith("/auth/config") ? new Response(JSON.stringify({ mode: "dev" }), { status: 200 }) : new Response("{}", { status: 404 })));
  window.history.pushState({}, "", "/manual");
  const { unmount } = render(<App />);
  const card = await screen.findByTestId("manual-card-classes");
  expect(card.querySelector("a")).toHaveAttribute("href", "/manual/classes");
  expect(screen.getByTestId("manual-section-skfitter-recipe-prayoga-skfitter-recipe-version-1"))
    .toHaveAttribute("href", "/manual/recipes#skfitter-recipe-prayoga-skfitter-recipe-version-1");
  expect(screen.getByTestId("public-sign-in")).toBeInTheDocument();
  unmount();
  window.history.pushState({}, "", "/manual/packages");
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Course packages" })).toBeInTheDocument();
  expect(screen.getByTestId("manual-text")).toHaveTextContent("prayoga-package.yaml");
  expect(screen.queryByRole("button", { name: "Log in" })).toBeNull();
});
