// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes A7: the questions of an assignment (the teacher writes them; Markdown + LaTeX), the student's answers
// (autosaved while the assignment is open, with the short history of earlier states), what a submission keeps
// (answers, attachments, runs), and a student's working answers for the teacher and TAs.
import { Accordion, Badge, Button, Card, Checkbox, Group, Modal, ScrollArea, SegmentedControl, Stack, Table, Text, TextInput, Textarea } from "@mantine/core";
import { NumberField, useNumbersValid } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { notifyError } from "../../components/Errors";
import { useKindLabel } from "../../components/Jobs";
import { GuideBox } from "./Guide";
import { Markdown } from "../../components/Markdown";
import { AttachmentView, FreezeArea } from "./Freeze";
import { del, formatDate, formatDuration, get, patch, post, put, type AnswerEntry, type AssignmentInfo, type Question,
  type QuestionKind, type Run, type SubmittedAnswer } from "../../lib/api";

export const KIND_LABEL: Record<QuestionKind, string> = { text: "text", number: "a number", figure: "a figure", table: "a table" };
const KINDS: QuestionKind[] = ["text", "number", "figure", "table"];
const kindsText = (k: QuestionKind[]) => k.map((x) => KIND_LABEL[x]).join(", ");

function QuestionHead({ q, extra }: { q: { number: number; kinds: QuestionKind[]; marks: number | null; require_frozen?: boolean };
  extra?: ReactNode }) {
  return (
    <Group gap="xs" mb={4}>
      <Text fw={700} size="sm">Question {q.number}</Text>
      <Text size="xs" c="dimmed">answer with {kindsText(q.kinds)}{q.marks != null ? ` · ${q.marks} marks` : ""}
        {q.require_frozen ? " · frozen from a run" : ""}</Text>
      {extra}
    </Group>
  );
}

// -- the teacher: questions ------------------------------------------------------------------------------------------
export function QuestionsEditor({ a, canEdit }: { a: AssignmentInfo; canEdit: boolean }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState<Question | "new" | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["assignment", a.id] });
  const move = useMutation({ mutationFn: (v: { q: Question; to: number }) => patch(`/questions/${v.q.id}`, { position: v.to }),
    onSuccess: refresh, onError: (e) => notifyError(e) });
  const remove = useMutation({ mutationFn: (q: Question) => del(`/questions/${q.id}`), onSuccess: refresh, onError: (e) => notifyError(e) });
  const qs = a.questions ?? [];
  return (
    <Card withBorder data-testid="questions">
      <Group justify="space-between" mb="xs">
        <Text fw={600} size="sm">Questions</Text>
        {canEdit && <Button size="xs" onClick={() => setEditing("new")} data-testid="question-add">Add a question</Button>}
      </Group>
      {!qs.length && <Text size="sm" c="dimmed">No questions: students submit their project only.{canEdit
        ? " Add questions for answers in words, numbers, figures and tables." : ""}</Text>}
      <Stack gap="sm">
        {qs.map((q, i) => (
          <div key={q.id} data-testid={`question-${q.number}`}>
            <QuestionHead q={q} extra={<>
              {q.version > 1 && <Badge size="xs" variant="light" color="gray">version {q.version}</Badge>}
              {canEdit && q.marks == null && <Badge size="xs" variant="light" color="orange" data-testid={`question-no-max-${q.number}`}
                title="Set a maximum to mark this question">no maximum: comment only</Badge>}
              {canEdit && <Group gap={2}>
                <Button size="compact-xs" variant="subtle" disabled={i === 0} onClick={() => move.mutate({ q, to: q.number - 1 })}
                  aria-label={`Move question ${q.number} up`}>↑</Button>
                <Button size="compact-xs" variant="subtle" disabled={i === qs.length - 1}
                  onClick={() => move.mutate({ q, to: q.number + 1 })} aria-label={`Move question ${q.number} down`}>↓</Button>
                <Button size="compact-xs" variant="subtle" onClick={() => setEditing(q)} data-testid={`question-edit-${q.number}`}>Edit</Button>
                <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove.mutate(q)}
                  data-testid={`question-delete-${q.number}`}>Delete</Button>
              </Group>}
            </>} />
            <Markdown source={q.text} math />
            {!!q.marking_guide && <Card withBorder bg="var(--mantine-color-gray-light)" p="xs" mt={4}
              data-testid={`question-guide-${q.number}`}>
              <Text size="xs" fw={600} c="dimmed">Marking guide (teacher and TAs only)</Text>
              <Markdown source={q.marking_guide} math />
            </Card>}
          </div>
        ))}
      </Stack>
      {canEdit && !!qs.length && a.status !== "draft" && <Text size="xs" c="dimmed" mt="xs">Students who have started
        are told when a question changes; their answers record the version they answered.</Text>}
      {editing && <QuestionModal assignmentId={a.id} q={editing === "new" ? null : editing}
        onClose={() => { setEditing(null); refresh(); }} />}
    </Card>
  );
}

function QuestionModal({ assignmentId, q, onClose }: { assignmentId: string; q: Question | null; onClose: () => void }) {
  const numbersOk = useNumbersValid();
  const [text, setText] = useState(q?.text ?? "");
  const [kinds, setKinds] = useState<string[]>(q?.kinds ?? ["text"]);
  const [marks, setMarks] = useState<number | string>(q?.marks ?? "");
  const [mustFreeze, setMustFreeze] = useState(!!q?.require_frozen);
  const [guide, setGuide] = useState(q?.marking_guide ?? "");
  const [view, setView] = useState("write");
  const save = useMutation({
    mutationFn: () => q
      ? patch(`/questions/${q.id}`, { text, kinds, require_frozen: mustFreeze, marking_guide: guide,
          ...(marks === "" ? { clear_marks: true } : { marks: Number(marks) }) })
      : post(`/assignments/${assignmentId}/questions`, { text, kinds, marks: marks === "" ? null : Number(marks),
          require_frozen: mustFreeze, marking_guide: guide }),
    onSuccess: onClose, onError: (e) => notifyError(e),
  });
  return (
    <Modal opened onClose={onClose} title={q ? `Question ${q.number}` : "New question"} size="lg" centered>
      <Stack>
        <SegmentedControl size="xs" value={view} onChange={setView} data={[{ value: "write", label: "Write" }, { value: "preview", label: "Preview" }]} />
        {view === "write"
          ? <Textarea label="Question" description="Markdown; LaTeX between $...$ (inline) or $$...$$ (display)" autosize
              minRows={5} value={text} onChange={(e) => setText(e.currentTarget.value)} data-testid="question-text" />
          : <Card withBorder mih={120}><Markdown source={text || "*(empty)*"} math testId="question-preview" /></Card>}
        <Checkbox.Group label="The answer has" value={kinds} onChange={setKinds}>
          <Group mt={4}>{KINDS.map((k) => <Checkbox key={k} value={k} label={k} data-testid={`kind-${k}`} />)}</Group>
        </Checkbox.Group>
        <NumberField label="Marks (maximum)" w={160} min={0} value={marks} onChange={setMarks} data-testid="question-marks"
          description={marks === "" || marks == null ? <Text span size="xs" c="orange" data-testid="question-marks-warning">
            Set a maximum to mark this question (without one it takes a comment only).</Text> : undefined} />
        <Checkbox label="Numbers, figures and tables must be frozen from a run (typed numbers do not count)"
          checked={mustFreeze} onChange={(ev) => setMustFreeze(ev.currentTarget.checked)} data-testid="question-must-freeze"
          disabled={!kinds.some((k) => k !== "text")} />
        <Textarea label="Marking guide (optional)" autosize minRows={2} value={guide} data-testid="question-guide"
          onChange={(e) => setGuide(e.currentTarget.value)}
          description="The expected answer and how to mark it: the teacher and TAs see it, students never do. Changing it
            makes no new version and sends no notice." />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={(!text.trim() || !kinds.length) || !numbersOk}
            data-testid="question-save">Save</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// -- the student: answers --------------------------------------------------------------------------------------------
export function useAnswers(assignmentId: string, enabled = true) {
  return useQuery({ queryKey: ["answers", assignmentId], queryFn: () => get<AnswerEntry[]>(`/assignments/${assignmentId}/answers`),
    enabled });
}

/** The questions with the student's answers. ``editable``: the assignment and class are open (autosave). Each answer
 *  has its frozen outputs and Freeze & Attach (A7b). */
export function AnswersPanel({ assignmentId, editable }: { assignmentId: string; editable: boolean }) {
  const q = useAnswers(assignmentId);
  if (!q.data) return null;
  if (!q.data.length) return <Text size="sm" c="dimmed">This assignment has no questions: submit your project.</Text>;
  return (
    <Stack gap="md" data-testid="answers">
      {q.data.map((e) => <AnswerBox key={e.question.id} e={e} editable={editable}
        attach={(x) => <FreezeArea assignmentId={assignmentId} e={x} editable={editable} />} />)}
    </Stack>
  );
}

const AUTOSAVE_MS = 1200;

function AnswerBox({ e, editable, attach }: { e: AnswerEntry; editable: boolean; attach?: (e: AnswerEntry) => ReactNode }) {
  const qc = useQueryClient();
  const [text, setText] = useState(e.text);
  const [state, setState] = useState<"saved" | "saving" | "unsaved" | "error">("saved");
  const [savedAt, setSavedAt] = useState(e.updated_at);
  const [view, setView] = useState("write");
  const [past, setPast] = useState<{ saved_at: string; text: string } | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef(text);
  latest.current = text;
  const save = async (value: string) => {
    setState("saving");
    try {
      const r = await put<{ updated_at: string }>(`/questions/${e.question.id}/answer`, { text: value });
      setSavedAt(r.updated_at);
      setState(latest.current === value ? "saved" : "unsaved");
      qc.invalidateQueries({ queryKey: ["answers"] });
    } catch (err) {
      setState("error");
      notifyError(err);
    }
  };
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  const change = (v: string) => {
    setText(v);
    setState("unsaved");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => save(v), AUTOSAVE_MS);
  };
  const stale = e.question_version != null && e.question_version < e.question.version;
  return (
    <Card withBorder data-testid={`answer-${e.question.number}`}>
      <QuestionHead q={e.question} extra={stale && <Badge size="xs" color="orange" variant="light"
        title="The question changed after you last saved your answer">question changed</Badge>} />
      <Markdown source={e.question.text} math />
      <Group justify="space-between" mt="xs" mb={4}>
        <SegmentedControl size="xs" value={view} onChange={setView} data={[{ value: "write", label: editable ? "Write" : "Text" },
          { value: "preview", label: "Preview" }]} />
        <Group gap="xs">
          <Text size="xs" c={state === "error" ? "red" : "dimmed"} data-testid={`answer-state-${e.question.number}`}>
            {state === "saving" ? "Saving…" : state === "unsaved" ? "Not saved yet" : state === "error" ? "Not saved - try again"
              : savedAt ? `Saved ${formatDate(savedAt, true)}` : ""}</Text>
          {!!e.history?.length && (
            <Button size="compact-xs" variant="subtle" onClick={() => setPast(e.history![0])}
              data-testid={`answer-history-${e.question.number}`}>Earlier versions ({e.history.length})</Button>)}
        </Group>
      </Group>
      {e.question.kinds.includes("number") && <NumberAnswer e={e} editable={editable} />}
      {e.question.require_frozen && e.question.kinds.some((k) => k !== "text") && (
        <Text size="xs" c="orange" mb={4} data-testid={`must-freeze-${e.question.number}`}>This question needs a frozen
          {" "}{e.question.kinds.filter((k) => k !== "text").map((k) => (k === "number" ? "value" : k)).join(" or ")} from one of
          your runs (Freeze & Attach); a typed number alone does not count.</Text>)}
      {view === "write"
        ? <Textarea autosize minRows={3} value={text} readOnly={!editable} onChange={(ev) => change(ev.currentTarget.value)}
            label={e.question.kinds.includes("number") ? "Explanation" : undefined}
            placeholder={editable ? "Your answer (Markdown; LaTeX between $...$)" : ""} data-testid={`answer-text-${e.question.number}`}
            onBlur={() => { if (state === "unsaved") { if (timer.current) clearTimeout(timer.current); save(text); } }} />
        : <Card withBorder mih={60} p="xs"><Markdown source={text || "*(no answer yet)*"} math /></Card>}
      {attach?.(e)}
      {past && (
        <Modal opened onClose={() => setPast(null)} title={`Question ${e.question.number}: earlier versions`} size="lg" centered>
          <Group gap={4} mb="xs">
            {e.history!.map((h) => <Button key={h.saved_at} size="compact-xs" variant={h === past ? "filled" : "default"}
              onClick={() => setPast(h)}>{formatDate(h.saved_at, true)}</Button>)}
          </Group>
          <Card withBorder><Markdown source={past.text || "*(empty)*"} math /></Card>
          {editable && <Group justify="flex-end" mt="sm"><Button size="xs" variant="light" onClick={() => { change(past.text); setPast(null); }}>
            Use this version</Button></Group>}
        </Modal>
      )}
    </Card>
  );
}

/** A question that must be frozen and has no frozen output yet. */
export function needsFreeze(e: AnswerEntry): boolean {
  return !!e.question.require_frozen && e.question.kinds.some((k) => k !== "text") && !e.attachments.length;
}

/** Before Submit: the questions without an answer - no explanation, no typed number and nothing attached, or (for a
 *  question that must be frozen) nothing frozen. */
export function unanswered(entries: AnswerEntry[] | undefined): number[] {
  return (entries ?? []).filter((e) => needsFreeze(e) || (!e.text.trim() && !(e.value ?? "").trim() && !e.attachments.length))
    .map((e) => e.question.number);
}

const NUMBER = /^[-+−]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+−]?\d+)?$/;

/** A number answer: the value (checked as a number) and its unit, saved as typed (autosave). */
function NumberAnswer({ e, editable }: { e: AnswerEntry; editable: boolean }) {
  const [value, setValue] = useState(e.value ?? "");
  const [unit, setUnit] = useState(e.unit ?? "");
  const [state, setState] = useState<"saved" | "saving" | "unsaved" | "bad">("saved");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  const save = async (v: string, u: string) => {
    if (v.trim() && !NUMBER.test(v.trim().replace(/\s/g, ""))) { setState("bad"); return; }
    setState("saving");
    try {
      await put(`/questions/${e.question.id}/answer`, { value: v, unit: u });
      setState("saved");
    } catch (err) {
      setState("bad");
      notifyError(err);
    }
  };
  const change = (v: string, u: string) => {
    setValue(v); setUnit(u); setState("unsaved");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => save(v, u), AUTOSAVE_MS);
  };
  return (
    <Group gap="xs" align="flex-end" mb="xs">
      <TextInput size="xs" w={160} label="Value" value={value} readOnly={!editable} placeholder="e.g. 32.3"
        onChange={(ev) => change(ev.currentTarget.value, unit)} data-testid={`answer-value-${e.question.number}`}
        error={state === "bad" ? "A number, e.g. 32.3 or -1.2e-3" : undefined} />
      <TextInput size="xs" w={120} label="Unit" value={unit} readOnly={!editable} placeholder="e.g. µeV"
        onChange={(ev) => change(value, ev.currentTarget.value)} data-testid={`answer-unit-${e.question.number}`} />
      <Text size="xs" c="dimmed" data-testid={`answer-value-state-${e.question.number}`}>{state === "saving" ? "Saving…"
        : state === "unsaved" ? "Not saved yet" : state === "saved" && (value || unit) ? "Saved" : ""}</Text>
    </Group>
  );
}

// -- what a submission keeps -----------------------------------------------------------------------------------------
export function SubmittedAnswers({ answers, guides = {}, printGuides = false }: { answers: SubmittedAnswer[];
    guides?: Record<string, string>; printGuides?: boolean }) {
  if (!answers.length) return null;
  return (
    <Card withBorder data-testid="submitted-answers" className="prayoga-print-flow">
      <Text fw={600} size="sm" mb="xs">Answers</Text>
      <Stack gap="md">
        {answers.map((x) => (
          <div key={x.question_id}>
            <QuestionHead q={x} extra={x.answered_version != null && x.answered_version < x.version
              && <Badge size="xs" color="orange" variant="light">answered version {x.answered_version} of {x.version}</Badge>} />
            <Markdown source={x.question} math />
            {!!guides[x.question_id] && <GuideBox guide={guides[x.question_id]} number={x.number} print={printGuides} />}
            <Card withBorder p="xs" mt={4} bg="var(--mantine-color-gray-0)">
              {!!(x.value ?? "").trim() && <Text size="sm" fw={600} ff="monospace" data-testid={`submitted-value-${x.number}`}>
                {x.value} {x.unit}</Text>}
              {x.answer.trim() ? <Markdown source={x.answer} math /> : <Text size="sm" c="dimmed">No written answer.</Text>}
              {x.attachments.map((a) => <AttachmentView key={a.id} a={a} />)}
            </Card>
          </div>
        ))}
      </Stack>
    </Card>
  );
}

export function RunsList({ runs }: { runs: Run[] }) {
  const label = useKindLabel();
  return (
    <Accordion variant="contained" data-testid="runs-list">
      <Accordion.Item value="runs">
        <Accordion.Control><Text size="sm" fw={600}>Runs until submission ({runs.length})</Text></Accordion.Control>
        <Accordion.Panel>
          {!runs.length ? <Text size="sm" c="dimmed">No calculations were run in this copy.</Text> : (
            <ScrollArea.Autosize mah={360}>
              <Table fz="xs" striped>
                <Table.Thead><Table.Tr><Table.Th>Started</Table.Th><Table.Th>Calculation</Table.Th><Table.Th>Status</Table.Th>
                  <Table.Th>Took</Table.Th><Table.Th>Run id</Table.Th><Table.Th>Parameters</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {runs.map((r) => (
                    <Table.Tr key={r.id}>
                      <Table.Td>{formatDate(r.started_at ?? r.created_at, true)}</Table.Td>
                      <Table.Td>{label(r.kind)}</Table.Td>
                      <Table.Td>{r.status}</Table.Td>
                      <Table.Td>{r.duration_s != null ? formatDuration(r.duration_s) : "-"}</Table.Td>
                      <Table.Td><Text ff="monospace" size="xs">{r.id.slice(0, 8)}</Text></Table.Td>
                      <Table.Td><Text size="xs" ff="monospace" lineClamp={2} title={JSON.stringify(r.params)}>
                        {JSON.stringify(r.params)}</Text></Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea.Autosize>
          )}
        </Accordion.Panel>
      </Accordion.Item>
    </Accordion>
  );
}

/** The teacher and TAs: one student's working answers (read-only). */
export function StudentAnswersModal({ assignmentId, student, onClose }: { assignmentId: string;
  student: { user_id: number; name: string }; onClose: () => void }) {
  const q = useQuery({ queryKey: ["answers-of", assignmentId, student.user_id],
    queryFn: () => get<AnswerEntry[]>(`/assignments/${assignmentId}/answers/${student.user_id}`) });
  return (
    <Modal opened onClose={onClose} title={`${student.name}: answers so far`} size="xl" centered>
      <Stack data-testid="student-answers">
        {(q.data ?? []).map((e) => (
          <div key={e.question.id}>
            <QuestionHead q={e.question} extra={<>
              {e.updated_at && <Text size="xs" c="dimmed">saved {formatDate(e.updated_at, true)}</Text>}
              {e.question_version != null && <Badge size="xs" variant="light" color={e.question_version < e.question.version ? "orange" : "gray"}
                data-testid={`answered-version-${e.question.number}`}>answered version {e.question_version} of {e.question.version}</Badge>}
            </>} />
            <Card withBorder p="xs">{!!(e.value ?? "").trim() && <Text size="sm" fw={600} ff="monospace">{e.value} {e.unit}</Text>}
              {e.text.trim() ? <Markdown source={e.text} math /> : <Text size="sm" c="dimmed">No answer yet.</Text>}
              {e.attachments.map((a) => <AttachmentView key={a.id} a={a} />)}</Card>
          </div>
        ))}
        <Text size="xs" c="dimmed">The working answers change until the student submits; the submissions keep what was submitted.</Text>
      </Stack>
    </Modal>
  );
}
