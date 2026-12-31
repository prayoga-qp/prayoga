// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// In-app marking: the staff's marking on a submission (marks within the maximum, a question without one takes a
// comment, the overall comment, the total; an older submission only after "Mark this one anyway"), Release marks with
// a confirmation, and the student's view before and after the release.
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { AssignmentInfo } from "../../lib/api";
import { LEAVE_WARNING, ReleaseMarks, SubmissionMarksCard, type SubmissionMarks } from "./Marks";

type Call = { method: string; path: string; body: any };
const json = (data: unknown, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());
function serve(routes: Record<string, (c: Call) => unknown>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const c = { method: init?.method ?? "GET", path: url.replace(/^\/api/, ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(c);
    const h = routes[`${c.method} ${c.path}`] ?? routes[c.path];
    return h ? json(h(c)) : json({ detail: "not found" }, 404);
  }));
  return calls;
}
const wrap = (el: React.ReactNode) => render(<MantineProvider><Notifications />
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{el}</QueryClientProvider></MantineProvider>);

const M: SubmissionMarks = { submission_id: 7, assignment_id: "a1", n: 2, m: 2, latest: true, released: false, released_at: null,
  released_by: null, can_mark: true, total: 3, max_total: 10, marked: true, comment: "", comment_marked_by: null, comment_marked_at: null,
  questions: [{ question_id: "q1", number: 1, text: "Gap?", max: 4, marks: 3, comment: "", marked_by: "Tom", marked_at: "2026-12-15T10:00:00Z" },
    { question_id: "q2", number: 2, text: "Discuss.", max: null, marks: null, comment: "", marked_by: null, marked_at: null },
    { question_id: "q3", number: 3, text: "Plot.", max: 6, marks: null, comment: "", marked_by: null, marked_at: null }] };

it("the staff mark: within the maximum, comment only without one, the overall comment, the total", async () => {
  const calls = serve({ "/submissions/7/marks": () => M, "PUT /submissions/7/marks": (c) => ({ ...M, total: 3 + (c.body.marks ?? 0) }) });
  wrap(<SubmissionMarksCard submissionId={7} />);
  expect(await screen.findByTestId("marks-total")).toHaveTextContent("Total 3 / 10");
  expect(screen.getByTestId("mark-none-q2")).toHaveTextContent("comment only");
  expect(screen.queryByTestId("mark-q2")).toBeNull();
  await userEvent.type(screen.getByTestId("mark-q3"), "7");
  expect(screen.getByTestId("mark-save-q3")).toBeDisabled();                            // over the maximum
  await userEvent.clear(screen.getByTestId("mark-q3"));
  await userEvent.type(screen.getByTestId("mark-q3"), "5");
  await userEvent.click(screen.getByTestId("mark-save-q3"));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ question_id: "q3", marks: 5, comment: "" }));
  expect(await screen.findByTestId("marks-total")).toHaveTextContent("Total 8 / 10");
  expect(screen.getByTestId("mark-saved-q3")).toBeInTheDocument();
  await userEvent.type(screen.getByTestId("mark-comment-q2"), "Good argument.");
  await userEvent.click(screen.getByTestId("mark-save-q2"));
  await waitFor(() => expect(calls.filter((c) => c.method === "PUT").at(-1)?.body).toEqual({ question_id: "q2", marks: null, comment: "Good argument." }));
  await userEvent.type(screen.getByTestId("mark-comment-overall"), "Well done.");
  await userEvent.click(screen.getByTestId("mark-save-overall"));
  await waitFor(() => expect(calls.filter((c) => c.method === "PUT").at(-1)?.body).toEqual({ question_id: "", marks: null, comment: "Well done." }));
});

it("Save all: every changed line in one request, the unsaved hint, and a warning before leaving", async () => {
  const saved = { ...M, total: 9, comment: "Well done.", questions: [{ ...M.questions![0], marks: 4 }, { ...M.questions![1], comment: "Fine." },
    { ...M.questions![2], marks: 5 }] };
  const calls = serve({ "/submissions/7/marks": () => M, "PUT /submissions/7/marks/all": () => ({ ...saved, changed: 4 }) });
  const confirm = vi.fn(() => false);
  vi.stubGlobal("confirm", confirm);
  wrap(<><a href="#away" data-testid="away">away</a><SubmissionMarksCard submissionId={7} /></>);
  expect(await screen.findByTestId("marks-save-all")).toBeDisabled();
  expect(screen.queryByTestId("marks-unsaved")).toBeNull();
  await userEvent.clear(screen.getByTestId("mark-q1"));
  await userEvent.type(screen.getByTestId("mark-q1"), "4");
  await userEvent.type(screen.getByTestId("mark-comment-q2"), "Fine.");
  await userEvent.type(screen.getByTestId("mark-q3"), "5");
  await userEvent.type(screen.getByTestId("mark-comment-overall"), "Well done.");
  expect(screen.getByTestId("marks-unsaved")).toHaveTextContent("Unsaved changes: 4 lines");
  expect(screen.getByTestId("mark-unsaved-q2")).toHaveTextContent("not saved");
  // leaving: the browser's warning on close / reload, and a question before following a link in the app
  const ev = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(ev);
  expect(ev.defaultPrevented).toBe(true);
  await userEvent.click(screen.getByTestId("away"));
  expect(confirm).toHaveBeenCalledWith(LEAVE_WARNING);
  // a mark over the maximum holds Save all back
  await userEvent.type(screen.getByTestId("mark-q3"), "0");                           // 50
  expect(screen.getByTestId("marks-save-all")).toBeDisabled();
  expect(screen.getByTestId("marks-unsaved")).toHaveTextContent("fix the marks shown in red");
  await userEvent.type(screen.getByTestId("mark-q3"), "{backspace}");
  await userEvent.click(screen.getByTestId("marks-save-all"));
  await waitFor(() => expect(calls.find((c) => c.path === "/submissions/7/marks/all")?.body).toEqual({ items: [
    { question_id: "q1", marks: 4, comment: "" }, { question_id: "q2", marks: null, comment: "Fine." },
    { question_id: "q3", marks: 5, comment: "" }, { question_id: "", marks: null, comment: "Well done." }] }));
  expect(await screen.findByTestId("marks-all-saved")).toHaveTextContent("all saved");
  expect(screen.queryByTestId("marks-unsaved")).toBeNull();
  expect(screen.getByTestId("marks-total")).toHaveTextContent("Total 9 / 10");
  // nothing unsaved: no more warnings
  confirm.mockClear();
  const ev2 = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(ev2);
  expect(ev2.defaultPrevented).toBe(false);
  await userEvent.click(screen.getByTestId("away"));
  expect(confirm).not.toHaveBeenCalled();
});

it("an older submission: labelled, marked only after Mark this one anyway (sent with not_latest)", async () => {
  const calls = serve({ "/submissions/7/marks": () => ({ ...M, latest: false, n: 1 }), "PUT /submissions/7/marks": () => ({ ...M, latest: false, n: 1 }) });
  wrap(<SubmissionMarksCard submissionId={7} />);
  expect(await screen.findByTestId("marks-not-latest")).toHaveTextContent("not the latest (submission 1 of 2)");
  expect(screen.queryByTestId("mark-q1")).toBeNull();
  await userEvent.click(screen.getByTestId("mark-anyway"));
  await userEvent.clear(screen.getByTestId("mark-q1"));
  await userEvent.type(screen.getByTestId("mark-q1"), "2");
  await userEvent.click(screen.getByTestId("mark-save-q1"));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ question_id: "q1", marks: 2, comment: "", not_latest: true }));
});

it("the student: nothing before the release; marks and comments after", async () => {
  serve({ "/submissions/7/marks": () => ({ submission_id: 7, assignment_id: "a1", n: 2, m: 2, latest: true, released: false,
    released_at: null, released_by: null, can_mark: false }) });
  const { unmount } = wrap(<SubmissionMarksCard submissionId={7} />);
  expect(await screen.findByTestId("marks-card")).toHaveTextContent("Marks are not released yet.");
  unmount();
  serve({ "/submissions/7/marks": () => ({ ...M, can_mark: false, released: true, released_by: "Tom", released_at: "2026-12-15T11:00:00Z",
    comment: "Well done." }) });
  wrap(<SubmissionMarksCard submissionId={7} />);
  expect(await screen.findByTestId("my-mark-1")).toHaveTextContent("3 / 4");
  expect(screen.getByTestId("my-mark-2")).toHaveTextContent("comment");
  expect(screen.getByTestId("marks-released")).toHaveTextContent("released by Tom");
  expect(screen.getByTestId("my-overall-comment")).toHaveTextContent("Well done.");
  expect(screen.queryByTestId("mark-q1")).toBeNull();
});

it("Release marks: asks first; then who released them and when", async () => {
  const a = { id: "a1", class_id: "k1", title: "Bands", description: "", status: "closed", due_at: null, created_at: "", updated_at: "",
    marks_released_at: null } as unknown as AssignmentInfo;
  const calls = serve({ "POST /assignments/a1/marks/release": () => ({ students: 3, released_by: "Tom", released_at: "" }) });
  const { unmount } = wrap(<ReleaseMarks a={a} />);
  await userEvent.click(screen.getByTestId("release-marks"));
  expect(calls.some((c) => c.method === "POST")).toBe(false);
  await userEvent.click(await screen.findByTestId("release-confirm"));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/assignments/a1/marks/release")).toBe(true));
  unmount();
  wrap(<ReleaseMarks a={{ ...a, marks_released_at: "2026-12-15T11:00:00Z", marks_released_by: "Tom" }} />);
  expect(screen.getByTestId("marks-released-line")).toHaveTextContent("Marks released by Tom on");
});

it("the marking panel: the marking guide beside its question, folded", async () => {
  serve({ "/submissions/7/marks": () => M });
  wrap(<SubmissionMarksCard submissionId={7} guides={{ q3: "A clean plot of the **DOS**." }} />);
  expect(await screen.findByTestId("guide-3")).toBeInTheDocument();
  expect(screen.queryByTestId("guide-1")).toBeNull();                                  // no guide: nothing
  await userEvent.click(screen.getByTestId("guide-toggle-3"));
  expect(screen.getByTestId("guide-3")).toHaveTextContent("A clean plot of the DOS.");
});
