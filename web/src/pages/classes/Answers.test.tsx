// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A7a: the teacher's questions (add with kinds and marks, preview, reorder), the student's answers (autosave,
// "question changed", earlier versions), the checklist before Submit, and what a submission keeps (answers, runs).
import { MantineProvider } from "@mantine/core";
import { Notifications } from "@mantine/notifications";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import type { AnswerEntry, AssignmentInfo, Question, Run, SubmittedAnswer } from "../../lib/api";
import { AnswersPanel, QuestionsEditor, RunsList, SubmittedAnswers, unanswered } from "./Answers";
import { SLOW_TEST } from "../../testing";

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

function wrap(el: React.ReactNode) {
  render(<MantineProvider><Notifications /><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter>{el}</MemoryRouter></QueryClientProvider></MantineProvider>);
}

const Q = (n: number, over: Partial<Question> = {}): Question => ({ id: `q${n}`, number: n, position: n, text: `Question text ${n}`,
  kinds: ["text"], marks: null, version: 1, updated_at: "", ...over });
const A = (over: Partial<AssignmentInfo> = {}): AssignmentInfo => ({ id: "a1", class_id: "k1", title: "Bands", description: "",
  status: "open", due_at: null, created_at: "", updated_at: "", ...over });

it("the teacher adds a question (kinds, marks) and moves one", async () => {
  const calls = serve({ "POST /assignments/a1/questions": () => Q(3), "PATCH /questions/q2": () => Q(2) });
  wrap(<QuestionsEditor a={A({ questions: [Q(1, { kinds: ["number", "figure"], marks: 4 }), Q(2, { version: 2 })] })} canEdit />);
  expect(screen.getByTestId("question-1")).toHaveTextContent("answer with a number, a figure · 4 marks");
  expect(screen.getByTestId("question-2")).toHaveTextContent("version 2");
  expect(screen.getByTestId("question-no-max-2")).toHaveTextContent("no maximum: comment only");   // marking needs one
  expect(screen.queryByTestId("question-no-max-1")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Move question 2 up" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ position: 1 }));
  await userEvent.click(screen.getByTestId("question-add"));
  await userEvent.type(await screen.findByTestId("question-text"), "Plot the bands of $MoS_2$.");
  await userEvent.click(screen.getByTestId("kind-figure"));
  expect(screen.getByTestId("question-marks-warning")).toHaveTextContent("Set a maximum to mark this question");
  await userEvent.type(screen.getByTestId("question-marks"), "3");
  expect(screen.queryByTestId("question-marks-warning")).toBeNull();
  await userEvent.click(screen.getByRole("radio", { name: "Preview" }));
  expect(await screen.findByTestId("question-preview")).toHaveTextContent("Plot the bands of");
  await userEvent.click(screen.getByTestId("question-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body)
    .toEqual({ text: "Plot the bands of $MoS_2$.", kinds: ["text", "figure"], marks: 3, require_frozen: false, marking_guide: "" }));
});

it("a TA sees the questions without the buttons", () => {
  serve({});
  wrap(<QuestionsEditor a={A({ questions: [Q(1)] })} canEdit={false} />);
  expect(screen.queryByTestId("question-add")).toBeNull();
  expect(screen.queryByTestId("question-edit-1")).toBeNull();
});

const entry = (n: number, over: Partial<AnswerEntry> = {}): AnswerEntry => ({ question: Q(n), text: "", question_version: null,
  updated_at: null, attachments: [], history: [], ...over });

it("the student's answers: autosave, question changed, earlier versions", SLOW_TEST, async () => {
  const calls = serve({
    "/assignments/a1/answers": () => [
      entry(1, { text: "1.8 eV", question_version: 1, updated_at: "2026-12-10T10:00:00Z", question: Q(1, { version: 2 }),
        history: [{ id: 5, saved_at: "2026-12-10T09:00:00Z", text: "1.2 eV" }] }),
      entry(2)],
    "PUT /questions/q2/answer": (c) => ({ question_id: "q2", text: c.body.text, question_version: 1, updated_at: "2026-12-13T10:00:00Z" }),
  });
  wrap(<AnswersPanel assignmentId="a1" editable />);
  const one = await screen.findByTestId("answer-1");
  expect(within(one).getByText("question changed")).toBeInTheDocument();
  await userEvent.type(screen.getByTestId("answer-text-2"), "Direct gap");
  expect(screen.getByTestId("answer-state-2")).toHaveTextContent("Not saved yet");
  await waitFor(() => expect(calls.filter((c) => c.method === "PUT").at(-1)?.body).toEqual({ text: "Direct gap" }), { timeout: 3000 });
  await waitFor(() => expect(screen.getByTestId("answer-state-2")).toHaveTextContent(/^Saved /));
  expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1);                  // one save after typing stops
  await userEvent.click(within(one).getByTestId("answer-history-1"));
  expect(await screen.findByText("1.2 eV")).toBeInTheDocument();
});

it("read-only when the assignment is closed; the checklist counts what has neither text nor attachments", async () => {
  serve({ "/assignments/a1/answers": () => [entry(1, { text: "x" }), entry(2)] });
  wrap(<AnswersPanel assignmentId="a1" editable={false} />);
  expect(await screen.findByTestId("answer-text-1")).toHaveAttribute("readonly");
  expect(unanswered([entry(1, { text: "x" }), entry(2), entry(3, { text: "  " }),
    entry(4, { attachments: [{ id: "f", question_id: "q4", kind: "value", label: "", name: "", content_type: "", size: 0,
      sha256: "", value: "1.8", provenance: {}, frozen_at: "" }] })])).toEqual([2, 3]);
});

it("what the submission keeps: answers against the question's version, and the runs", async () => {
  serve({});
  const answers: SubmittedAnswer[] = [
    { question_id: "q1", number: 1, question: "Gap?", kinds: ["number"], marks: 2, version: 2, answer: "1.8 eV",
      answered_version: 1, updated_at: "", attachments: [] },
    { question_id: "q2", number: 2, question: "Why?", kinds: ["text"], marks: null, version: 1, answer: "",
      answered_version: null, updated_at: null, attachments: [] }];
  const runs: Run[] = [{ id: "run1abcdefgh", kind: "properties.electronic", status: "succeeded", params: { nk: 40 },
    created_at: "2026-12-10T09:00:00Z", started_at: "2026-12-10T09:00:00Z", finished_at: "2026-12-10T09:02:00Z",
    duration_s: 120, cpu_seconds: 100 }];
  wrap(<><SubmittedAnswers answers={answers} /><RunsList runs={runs} /></>);
  const box = screen.getByTestId("submitted-answers");
  expect(box).toHaveTextContent("answered version 1 of 2");
  expect(box).toHaveTextContent("No written answer.");
  await userEvent.click(screen.getByText("Runs until submission (1)"));
  expect(await screen.findByText("run1abcd")).toBeInTheDocument();
  expect(screen.getByText('{"nk":40}')).toBeInTheDocument();
});
// NumberField (21 Dec 2026): a number typed keystroke by keystroke reaches the request as typed (1e-12 stayed 0.12)
it("a question's marks typed as 2.5 reach the request as 2.5", async () => {
  const calls = serve({ "POST /assignments/a1/questions": () => Q(3) });
  wrap(<QuestionsEditor a={A({ questions: [] })} canEdit />);
  await userEvent.click(screen.getByTestId("question-add"));
  await userEvent.type(await screen.findByTestId("question-text"), "Gap?");
  await userEvent.type(screen.getByTestId("question-marks"), "2.5");
  expect((screen.getByTestId("question-marks") as HTMLInputElement).value).toBe("2.5");
  await userEvent.click(screen.getByTestId("question-save"));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ marks: 2.5 }));
});
