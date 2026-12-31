// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A5c: a notice leads to where one acts (the link, in words; Accept / Decline of an invitation in the notice,
// or why it is hidden); the invitations list says why an invitation is hidden; a submitted snapshot's header.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { InvitationsCard, ViewOnlyNote } from "../components/Sharing";
import type { Notice, ProjectDetail, SnapshotInfo } from "../lib/api";
import { linkLabel, NoticeActions } from "./Account";
import { SnapshotHeader } from "./ProjectDetail";

const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

function wrap(el: React.ReactNode) {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient()}><MemoryRouter>{el}</MemoryRouter>
  </QueryClientProvider></MantineProvider>);
}
const notice = (over: Partial<Notice>): Notice => ({ id: 1, kind: "class", title: "t", body: "", created_at: "", read: false, ...over });

it("the link of a notice, in words", () => {
  expect(linkLabel("/classes/k1?tab=people")).toBe("Open the requests");
  expect(linkLabel("/classes/k1")).toBe("Open the class");
  expect(linkLabel("/assignments/a1")).toBe("Open the assignment");
  expect(linkLabel("/m/negf/examples/negf-zigzag-ribbon")).toBe("Open the illustrative project");
  expect(linkLabel("/")).toBe("Illustrative projects (Home)");
});

it("a notice: its link; an invitation's Accept / Decline; a hidden one says why", async () => {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => { calls.push(`${init?.method ?? "GET"} ${url}`); return json({}); }));
  wrap(<>
    <NoticeActions n={notice({ id: 1, kind: "grant", link: "/m/negf/examples/negf-zigzag-ribbon" })} />
    <NoticeActions n={notice({ id: 2, kind: "invitation", ref: "p1", link: "/projects", invitation: "pending" })} />
    <NoticeActions n={notice({ id: 3, kind: "invitation", ref: "p2", link: "/projects", invitation: "hidden",
      hidden_reason: "hidden while you're a student in “Nano”" })} />
    <NoticeActions n={notice({ id: 4, kind: "invitation", ref: "p3", link: "/projects", invitation: "done" })} />
  </>);
  expect(screen.getByTestId("notice-link-1")).toHaveAttribute("href", "/m/negf/examples/negf-zigzag-ribbon");
  expect(screen.getByTestId("notice-hidden-3")).toHaveTextContent("student in “Nano”");
  expect(screen.queryByTestId("notice-accept-3")).toBeNull();
  expect(screen.queryByTestId("notice-actions-4")).toBeNull();
  expect(screen.queryByTestId("notice-link-4")).toBeNull();
  await userEvent.click(screen.getByTestId("notice-accept-2"));
  await waitFor(() => expect(calls.some((c) => c.endsWith("/me/invitations/p1/accept"))).toBe(true));
});

it("the invitations list: a hidden invitation has no Accept", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => json([
    { project_id: "p1", project: "Haldane", product: "properties", role: "viewer", invited_by: "Tina", created_at: "",
      hidden: true, hidden_reason: "hidden while you're a student in “Nano”" },
    { project_id: "p2", project: "Plain", product: "dft", role: "viewer", invited_by: "Tina", created_at: "", hidden: false }])));
  wrap(<InvitationsCard />);
  expect(await screen.findByTestId("hidden-p1")).toHaveTextContent("student in “Nano”");
  expect(screen.queryByTestId("accept-p1")).toBeNull();
  expect(screen.getByTestId("accept-p2")).toBeInTheDocument();
});

const SNAP: SnapshotInfo = { assignment_id: "a1", assignment: "Bands", class_id: "k1", class_title: "Nano", student_id: 3,
  student: "Sam", email: "sam@example.org", mine: false, submitted_at: "2026-12-02T10:00:00Z", n: 1, m: 2, late: true,
  due_at: "2026-12-01T10:00:00Z", note: "first go", student_removed: false, copy_id: "c1", title: "Bands — Sam — submission 1",
  others: [{ project_id: "s2", n: 2, submitted_at: "2026-12-03T10:00:00Z", late: true }] };
const project = (s: SnapshotInfo): ProjectDetail => ({ id: "s1", product: "dft", name: s.title, settings: {}, created_at: "",
  updated_at: "", files: [], jobs: [], assignment_id: "a1", frozen_at: "2026-12-02T10:00:00Z", submission: s,
  my_role: "viewer", can: { view: true, download: true, export: true } } as unknown as ProjectDetail);

it("the snapshot's header for the staff and for the student; no view-only box", () => {
  wrap(<><SnapshotHeader project={project(SNAP)} /><ViewOnlyNote project={project(SNAP)} /></>);
  const line = screen.getByTestId("snapshot-line");
  expect(line).toHaveTextContent(/^Submitted by Sam \(sam@example.org\) · .* · submission 1 of 2 · late \(due /);
  expect(screen.getByTestId("snapshot-note-text")).toHaveTextContent("first go");
  expect(screen.getByRole("link", { name: "Bands" })).toHaveAttribute("href", "/assignments/a1");
  expect(screen.getByTestId("snapshot-copy")).toHaveAttribute("href", "/projects/c1");
  expect(screen.getByRole("link", { name: "submission 2 (late)" })).toHaveAttribute("href", "/projects/s2");
  expect(screen.queryByTestId("view-only-note")).toBeNull();
  const print = vi.spyOn(window, "print").mockImplementation(() => undefined);
  screen.getByTestId("snapshot-print").click();
  expect(print).toHaveBeenCalled();
  print.mockRestore();
  document.body.innerHTML = "";
  wrap(<SnapshotHeader project={project({ ...SNAP, mine: true, email: undefined, late: false, note: "" })} />);
  expect(screen.getByTestId("snapshot-line")).toHaveTextContent(/^Submitted by you · .* on time/);
  expect(screen.getByTestId("snapshot-copy")).toHaveTextContent("your working copy");
});

it("the print's cover names the student and roll number, whoever prints it (the student included)", () => {
  wrap(<SnapshotHeader project={project({ ...SNAP, mine: true, roll_number: "23B0001" })} />);
  const cover = screen.getByTestId("print-cover");
  expect(cover).toHaveClass("prayoga-print-only");                                  // only in print
  expect(screen.getByTestId("snapshot-header")).toHaveClass("prayoga-noprint");     // "Submitted by you" stays on screen
  for (const [id, text] of [["student", "Sam"], ["roll", "23B0001"], ["class", "Nano"], ["assignment", "Bands"],
    ["n", "1 of 2"], ["late", "late"], ["note", "first go"]]) {
    expect(screen.getByTestId(`cover-${id}`)).toHaveTextContent(text);
  }
  expect(cover).not.toHaveTextContent(/\byou\b/);
});
