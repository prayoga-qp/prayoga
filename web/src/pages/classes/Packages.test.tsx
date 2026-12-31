// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Course packages (G9c): the libraries page (add where allowed, delete with a confirmation), "From a course package…"
// on a class (use some assignments; import a file and use it), "vN available" on an assignment, and the marking
// guide in the question editor (written by the teacher, shown to the staff).
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { AssignmentInfo } from "../../lib/api";
import { navSections } from "../../components/Layout";
import type { PackagesView } from "../../lib/packages";
import { QuestionsEditor } from "./Answers";
import { PackageLine, Packages, UsePackageModal } from "./Packages";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

function serve(routes: Record<string, (c: Call) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const raw = init?.body;
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""),
      body: raw instanceof FormData ? raw : raw ? JSON.parse(String(raw)) : undefined };
    calls.push(c);
    const h = routes[`${c.method} ${c.path}`] ?? routes[c.path];
    if (!h) return json({ detail: "not found" }, 404);
    return json(h(c));
  }));
  return calls;
}

function show(ui: React.ReactNode) {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider></MantineProvider>);
}

const pkg = (over: Record<string, unknown> = {}) => ({
  id: "p1", library: "site", group_id: null, group: null, mine: false, key: "nano", version: 1, title: "Nano labs",
  author: "A. Teacher", licence: "All rights reserved", description: "", size: 900, sha256: "x", uploaded_by: "Admin",
  uploaded_at: "2026-12-18T10:00:00Z", can_delete: false, assignments: [
    { key: "a1", title: "Bands", start: { project: "projects/a1" }, questions: 2, marks: 5 },
    { key: "a2", title: "Transport", start: { example: "negf-zigzag-ribbon" }, questions: 1, marks: 0 }], ...over });

const VIEW: PackagesView = {
  libraries: [{ library: "user", group_id: null, name: "My library", can_add: true },
              { library: "site", group_id: null, name: "Site library", can_add: false },
              { library: "group", group_id: "g1", name: "IIT Bombay library", can_add: true }],
  packages: [pkg() as never, pkg({ id: "p2", library: "user", mine: true, version: 2, can_delete: true }) as never],
};

it("the libraries page: each library with its packages; add where allowed; delete with a confirmation", async () => {
  const calls = serve({ "/packages": () => VIEW, "DELETE /packages/p2": () => ({ ok: true }),
    "POST /packages?library=group&group_id=g1": () => pkg({ id: "p3", version: 3 }) });
  show(<Packages />);
  expect(await screen.findByTestId("library-site")).toHaveTextContent("Nano labs");
  expect(screen.getByTestId("library-site")).toHaveTextContent("2 assignments: Bands, Transport");
  expect(screen.getByTestId("library-group:g1")).toHaveTextContent("No packages yet.");
  expect(screen.queryByTestId("package-delete-p1")).toBeNull();                 // the site's: not hers to delete
  await userEvent.click(screen.getByTestId("package-delete-p2"));
  await userEvent.click(await screen.findByTestId("package-delete-confirm"));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/packages/p2")).toBe(true));
  await userEvent.click(screen.getByTestId("package-add"));
  await userEvent.click(await screen.findByTestId("package-library"));
  await userEvent.click(await screen.findByRole("option", { name: "IIT Bombay library", hidden: true }));
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await userEvent.upload(input, new File(["PK"], "nano-v3.prayoga-course", { type: "application/zip" }));
  await userEvent.click(screen.getByTestId("package-add-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toBeInstanceOf(FormData));
  expect((calls.find((c) => c.method === "POST")!.body as FormData).get("file")).toBeInstanceOf(File);
});

it("From a course package…: some assignments of a library's package, or a file imported and used", async () => {
  const calls = serve({ "/packages": () => VIEW, "POST /classes/k1/packages/p1/use": () => [{ id: "a9" }],
    "POST /classes/k1/packages/import": () => [{ id: "a10" }, { id: "a11" }] });
  const onClose = vi.fn();
  show(<UsePackageModal classId="k1" onClose={onClose} />);
  await userEvent.click(await screen.findByTestId("use-package"));
  await userEvent.click(await screen.findByRole("option", { name: "Nano labs · nano v1 (Site library)", hidden: true }));
  expect(screen.getByTestId("use-item-a2")).toBeInTheDocument();
  expect(screen.getByText(/Transport · 1 question · starts from negf-zigzag-ribbon/)).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("use-item-a2"));
  await userEvent.click(screen.getByTestId("use-package-save"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/k1/packages/p1/use")?.body).toEqual({ items: ["a2"] }));
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(await screen.findByText(/1 draft assignment added/)).toBeInTheDocument();
});

it("Import and use in class: the file is sent as a form", async () => {
  const calls = serve({ "/packages": () => ({ libraries: VIEW.libraries, packages: [] }),
    "POST /classes/k1/packages/import": () => [{ id: "a10" }, { id: "a11" }] });
  show(<UsePackageModal classId="k1" onClose={() => undefined} />);
  expect(await screen.findByTestId("packages-none")).toBeInTheDocument();
  expect(screen.getByTestId("import-package-save")).toBeDisabled();
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await userEvent.upload(input, new File(["PK"], "nano-v1.prayoga-course"));
  await userEvent.click(screen.getByTestId("import-package-save"));
  await waitFor(() => expect(calls.find((c) => c.path === "/classes/k1/packages/import")?.body).toBeInstanceOf(FormData));
  expect(await screen.findByText(/2 draft assignments added/)).toBeInTheDocument();
});

it("an assignment from a package: its version, and vN available", () => {
  show(<PackageLine p={{ id: "p1", key: "nano", item: "a1", version: 1, newer: { id: "p2", version: 2, title: "Nano", library: "site" } }} />);
  expect(screen.getByTestId("assignment-package")).toHaveTextContent("From the course package nano v1");
  expect(screen.getByTestId("package-newer")).toHaveTextContent("v2 available");
});

it("the marking guide: written in the question editor, shown to the staff", async () => {
  const a = { id: "a1", class_id: "k1", title: "Bands", description: "", status: "draft", due_at: null,
    created_at: "", updated_at: "", questions: [{ id: "q1", number: 1, position: 1, text: "The gap?", kinds: ["number"],
      marks: 4, version: 1, updated_at: "", marking_guide: "About **6 eV**." }] } as unknown as AssignmentInfo;
  const calls = serve({ "PATCH /questions/q1": () => ({}) });
  show(<QuestionsEditor a={a} canEdit />);
  expect(screen.getByTestId("question-guide-1")).toHaveTextContent("Marking guide (teacher and TAs only)");
  expect(screen.getByTestId("question-guide-1")).toHaveTextContent("About 6 eV.");
  await userEvent.click(screen.getByTestId("question-edit-1"));
  const box = await screen.findByTestId("question-guide");
  expect(box).toHaveValue("About **6 eV**.");
  await userEvent.clear(box);
  await userEvent.type(box, "6.0 eV");
  await userEvent.click(screen.getByTestId("question-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body.marking_guide).toBe("6.0 eV"));
});

it("the menu: Course packages for teachers and admins, where classes are", () => {
  const items = (packages: boolean, classes = true) =>
    navSections([], false, false, classes, packages).flatMap((s) => s.items.map((i) => i.to));
  expect(items(true)).toContain("/packages");
  expect(items(false)).not.toContain("/packages");
  expect(items(true, false)).not.toContain("/packages");
});

it("Export as course package…: the chosen assignments, key and version; downloaded and added to my library", async () => {
  const { ExportPackageModal, keyOf } = await import("./Packages");
  expect(keyOf("Nanoelectronics (Spring 2027)")).toBe("nanoelectronics-spring-2027");
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  const calls = serve({ "/packages": () => VIEW, "POST /classes/k1/packages/export": () => ({}) });
  const k = { id: "k1", title: "Nano 2027", assignments: [{ id: "a1", title: "Bands" }, { id: "a2", title: "DOS" }] } as never;
  show(<ExportPackageModal k={k} onClose={() => undefined} />);
  expect(screen.getByTestId("export-key")).toHaveValue("nano-2027");
  await userEvent.click(screen.getByTestId("export-item-a2"));                   // untick DOS
  await userEvent.click(await screen.findByTestId("export-to-user"));
  expect(screen.queryByTestId("export-to-site")).toBeNull();                     // not hers to add to
  await userEvent.click(screen.getByTestId("export-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ assignment_ids: ["a1"],
    key: "nano-2027", version: 1, title: "Nano 2027", author: "", licence: "All rights reserved", libraries: ["user"],
    download: true }));
  await waitFor(() => expect(click).toHaveBeenCalled());
  click.mockRestore();
});

it("the marking guide where marking happens: folded under each submitted answer; printed only when students see it", async () => {
  const { SubmittedAnswers } = await import("./Answers");
  const answers = [{ question_id: "q1", number: 1, question: "The gap?", kinds: ["number"], marks: 4, version: 1,
    answered_version: 1, answer: "6 eV", value: "", unit: "", attachments: [] }] as never;
  show(<SubmittedAnswers answers={answers} guides={{ q1: "About **6 eV**." }} />);
  const box = screen.getByTestId("guide-1");
  expect(box.querySelector(".prayoga-print-only")).toBeNull();                   // staff only: not in the print
  await userEvent.click(screen.getByTestId("guide-toggle-1"));
  expect(screen.getByTestId("guide-toggle-1")).toHaveTextContent("Hide the marking guide");
  expect(box).toHaveTextContent("About 6 eV.");
});

it("an assignment from a package names the library it came from", () => {
  show(<PackageLine p={{ id: "p1", key: "dry-run", item: "a1", version: 1, library: "IIT Bombay library", newer: null }} />);
  expect(screen.getByTestId("assignment-package")).toHaveTextContent("From the course package dry-run v1 (IIT Bombay library)");
  expect(screen.queryByTestId("package-newer")).toBeNull();
});
