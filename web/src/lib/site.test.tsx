// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Site types (groups G1): on a research site the menu has no Classes or Study, the class pages say they are not on
// this site, and Admin has no Classes or Studies tab; every type shows on the admin page.
import { MantineProvider } from "@mantine/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { ClassesOnly } from "../components/ClassesOnly";
import { navSections } from "../components/Layout";
import { Admin } from "../pages/admin/Admin";

const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());
const SITE = (type: string) => ({ type, label: { research: "Research", edu: "Education", both: "Research and education" }[type],
  classes: type !== "research", student_signup: type !== "research", teacher_request: type !== "research", students_by_default: type === "edu" });
function serve(type: string) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url.endsWith("/site")) return json(SITE(type));
    if (url.endsWith("/me")) return json({ id: 1, role: "admin", name: "Admin", usage: {}, limits: {}, overrides: {} });
    return json([]);
  }));
}
const wrap = (el: React.ReactNode) => render(<MantineProvider><QueryClientProvider client={new QueryClient()}>
  <MemoryRouter>{el}</MemoryRouter></QueryClientProvider></MantineProvider>);

it("the menu: no Classes or Study on a research site", () => {
  const labels = (classes: boolean) => navSections(undefined, true, true, classes).flatMap((s) => s.items.map((i) => i.label));
  expect(labels(true)).toEqual(expect.arrayContaining(["Classes", "Study"]));
  expect(labels(false)).not.toContain("Classes");
  expect(labels(false)).not.toContain("Study");
  expect(labels(false)).toContain("References");
});

it.each(["research", "edu", "both"])("a %s site: the class pages and the admin page", async (type) => {
  serve(type);
  wrap(<><ClassesOnly><div data-testid="class-page">classes</div></ClassesOnly><Admin /></>);
  await waitFor(() => expect(screen.getByTestId("site-type")).toHaveTextContent(`Site: ${SITE(type).label}`));
  await waitFor(() => expect(!!screen.queryByTestId("no-classes")).toBe(type === "research"));
  expect(!!screen.queryByTestId("class-page")).toBe(type !== "research");
  expect(!!screen.queryByRole("tab", { name: "Classes" })).toBe(type !== "research");
  expect(!!screen.queryByRole("tab", { name: "Studies" })).toBe(type !== "research");
});

it("the note on hidden illustrative projects says why: an education site (G7)", async () => {
  const { ExamplesHiddenNote } = await import("../components/Layout");
  const { unmount } = render(<MantineProvider><ExamplesHiddenNote granted={[]} reasons={["site"]} /></MantineProvider>);
  expect(screen.getByTestId("examples-hidden")).toHaveTextContent("only the illustrative projects your group allows are open (none yet: ask your group admin)");
  unmount();
  const second = render(<MantineProvider><ExamplesHiddenNote granted={["a"]} reasons={["site", "class"]}
    groupAllowed={["a", "b", "c"]} /></MantineProvider>);
  expect(screen.getByTestId("examples-hidden")).toHaveTextContent(
    "hidden while you are a student in an open class; your group allows: these 3; 1 opened to you.");
  second.unmount();
  render(<MantineProvider><ExamplesHiddenNote granted={[]} reasons={["site", "account"]} /></MantineProvider>);
  expect(screen.getByTestId("examples-hidden")).toHaveTextContent(
    "are closed for your account by an administrator; your group allows: none (ask your group admin).");
});
