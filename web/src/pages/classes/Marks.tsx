// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// In-app marking (15 Dec 2026): on a submission's page the teacher and TAs give marks per question (out of its
// maximum; a question without one takes a comment only), comments and an overall comment, and see the total; an older
// submission is marked only after "Mark this one anyway" (labelled "not the latest"). The assignment page has Release
// marks (the teacher or a TA; once; the marked students get a notice and an e-mail). Students see their marks on the
// submission's page after the release. polish-0021: Save all (every changed line in one request), "Unsaved changes",
// and a warning when the page is left with unsaved marks.
import { Alert, Badge, Button, Card, Group, Modal, Stack, Table, Text, Textarea } from "@mantine/core";
import { NumberField, useNumbersValid } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { formatDate, get, post, put, type AssignmentInfo } from "../../lib/api";
import { GuideBox } from "./Guide";

export interface MarkRow { question_id: string; number: number; text: string; max: number | null; marks: number | null;
  comment: string; marked_by: string | null; marked_at: string | null }
export interface SubmissionMarks {
  submission_id: number; assignment_id: string; n: number; m: number; latest: boolean; released: boolean;
  released_at: string | null; released_by: string | null; can_mark: boolean;
  questions?: MarkRow[]; comment?: string; comment_marked_by?: string | null; comment_marked_at?: string | null;
  total?: number; max_total?: number; marked?: boolean;
}

export const fmtMarks = (x: number) => (Number.isInteger(x) ? String(x) : x.toFixed(2).replace(/0+$/, ""));

type LineRow = { question_id: string; max: number | null; marks: number | null; comment: string; marked_by: string | null; marked_at: string | null };
/** What is typed in a line, not saved yet. */
export type Draft = { marks: number | ""; comment: string };
const baseDraft = (r: LineRow): Draft => ({ marks: r.marks ?? "", comment: r.comment });
const isChanged = (r: LineRow, d: Draft) => (d.marks === "" ? null : Number(d.marks)) !== r.marks || d.comment.trim() !== r.comment;
const isOver = (r: LineRow, d: Draft) => r.max != null && d.marks !== "" && (Number(d.marks) < 0 || Number(d.marks) > r.max);
const itemOf = (r: LineRow, d: Draft) => ({ question_id: r.question_id, marks: r.max != null && d.marks !== "" ? Number(d.marks) : null,
  comment: d.comment });

/** One question's marks and comment (or the overall comment): its own Save when changed, then "saved". The typed
 * values live in the card, so Save all can save every changed line at once. */
function MarkLine({ submissionId, row, draft, setDraft, notLatest, onSaved }: { submissionId: number; row: LineRow; draft: Draft;
  setDraft: (d: Draft) => void; notLatest: boolean; onSaved: (r: SubmissionMarks, ids: string[]) => void }) {
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: () => put<SubmissionMarks>(`/submissions/${submissionId}/marks`, { ...itemOf(row, draft),
      ...(notLatest ? { not_latest: true } : {}) }),
    onSuccess: (r) => { setSaved(true); window.setTimeout(() => setSaved(false), 3000); onSaved(r, [row.question_id]); },
    onError: (e) => notifyError(e) });
  const changed = isChanged(row, draft);
  const over = isOver(row, draft);
  const id = row.question_id || "overall";
  return (
    <Group align="flex-end" gap="xs" wrap="nowrap">
      {row.max != null ? <NumberField size="xs" w={110} label={`Marks (of ${fmtMarks(row.max)})`} step={0.5}
          value={draft.marks} onChange={(v) => setDraft({ ...draft, marks: v === "" ? "" : Number(v) })}
          error={over ? `0 to ${fmtMarks(row.max)}` : undefined} data-testid={`mark-${id}`} />
        : row.question_id ? <Text size="xs" c="dimmed" w={110} data-testid={`mark-none-${id}`}>no maximum: comment only</Text> : null}
      <Textarea size="xs" autosize minRows={1} style={{ flex: 1 }} label={row.question_id ? "Comment" : "Overall comment"}
        value={draft.comment} onChange={(e) => setDraft({ ...draft, comment: e.currentTarget.value })} data-testid={`mark-comment-${id}`} />
      <Stack gap={0} align="flex-start">
        <Button size="compact-xs" variant={changed ? "filled" : "default"} disabled={!changed || over} loading={save.isPending}
          onClick={() => save.mutate()} data-testid={`mark-save-${id}`}>Save</Button>
        {saved ? <Text size="xs" c="teal" data-testid={`mark-saved-${id}`}>✓ saved</Text>
          : changed ? <Text size="xs" c="orange" data-testid={`mark-unsaved-${id}`}>not saved</Text>
          : row.marked_by && <Text size="xs" c="dimmed">{row.marked_by}, {formatDate(row.marked_at, true)}</Text>}
      </Stack>
    </Group>
  );
}

export const LEAVE_WARNING = "You have marks or comments that are not saved. Leave this page and lose them?";

/** While ``dirty``: a warning when the page is closed or reloaded (the browser's own) and when a link inside the app is
 * followed (asked first; Cancel stays on the page). */
export function useLeaveWarning(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const unload = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    const click = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!a || a.target === "_blank" || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
      if (a.closest("[data-marks-card]")) return;
      if (!window.confirm(LEAVE_WARNING)) { e.preventDefault(); e.stopPropagation(); }
    };
    window.addEventListener("beforeunload", unload);
    document.addEventListener("click", click, true);
    return () => { window.removeEventListener("beforeunload", unload); document.removeEventListener("click", click, true); };
  }, [dirty]);
}

/** Under a submission: the marking (teacher, TAs) or the released marks (the student). */
export function SubmissionMarksCard({ submissionId, guides = {} }: { submissionId: number; guides?: Record<string, string> }) {
  const numbersOk = useNumbersValid();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["marks", submissionId], queryFn: () => get<SubmissionMarks>(`/submissions/${submissionId}/marks`) });
  const [notLatest, setNotLatest] = useState(false);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [allSaved, setAllSaved] = useState(false);
  const m = q.data;
  const lines: LineRow[] = m?.can_mark ? [...(m.questions ?? []), { question_id: "", max: null, marks: null,
    comment: m.comment ?? "", marked_by: m.comment_marked_by ?? null, marked_at: m.comment_marked_at ?? null }] : [];
  const draftOf = (r: LineRow) => drafts[r.question_id] ?? baseDraft(r);
  const changed = lines.filter((r) => isChanged(r, draftOf(r)));
  const editable = !!m && (m.latest || notLatest);
  useLeaveWarning(editable && changed.length > 0);
  const set = (r: SubmissionMarks, ids: string[]) => {
    qc.setQueryData(["marks", submissionId], r); qc.invalidateQueries({ queryKey: ["assignment", r.assignment_id] });
    setDrafts((d) => { const n = { ...d }; ids.forEach((i) => delete n[i]); return n; });
  };
  const saveAll = useMutation({
    mutationFn: () => put<SubmissionMarks>(`/submissions/${submissionId}/marks/all`, {
      items: changed.map((r) => itemOf(r, draftOf(r))), ...(notLatest ? { not_latest: true } : {}) }),
    onSuccess: (r) => { set(r, changed.map((x) => x.question_id)); setAllSaved(true); window.setTimeout(() => setAllSaved(false), 3000); },
    onError: (e) => notifyError(e) });
  if (q.error) return <ErrorBox error={q.error} />;
  if (!m) return null;
  const head = (
    <Group gap="xs" mb="xs">
      <Text fw={600} size="sm">Marks</Text>
      {!m.latest && <Badge size="xs" color="orange" variant="light" data-testid="marks-not-latest">not the latest (submission {m.n} of {m.m})</Badge>}
      {m.released ? <Badge size="xs" color="teal" variant="light" data-testid="marks-released">released{m.released_by ? ` by ${m.released_by}` : ""} {formatDate(m.released_at)}</Badge>
        : <Badge size="xs" color="gray" variant="light">not released</Badge>}
      {m.total != null && m.max_total != null && m.marked && <Text size="sm" fw={600} data-testid="marks-total">
        Total {fmtMarks(m.total)} / {fmtMarks(m.max_total)}</Text>}
    </Group>
  );
  if (!m.can_mark) {
    if (!m.released || !m.questions) return <Card withBorder data-testid="marks-card"><Text size="sm" c="dimmed">Marks are not released yet.</Text></Card>;
    return (
      <Card withBorder data-testid="marks-card">
        {head}
        <Table fz="sm"><Table.Tbody>
          {m.questions.map((r) => (
            <Table.Tr key={r.question_id}><Table.Td w={60}>Q{r.number}</Table.Td>
              <Table.Td w={120} data-testid={`my-mark-${r.number}`}>{r.max != null ? `${r.marks != null ? fmtMarks(r.marks) : "-"} / ${fmtMarks(r.max)}` : "comment"}</Table.Td>
              <Table.Td>{r.comment}</Table.Td></Table.Tr>))}
        </Table.Tbody></Table>
        {m.comment && <Text size="sm" mt="xs" style={{ whiteSpace: "pre-wrap" }} data-testid="my-overall-comment">{m.comment}</Text>}
        <Text size="xs" c="dimmed" mt={4}>Totals count the questions that have marks.</Text>
      </Card>
    );
  }
  const invalid = changed.some((r) => isOver(r, draftOf(r)));
  const line = (r: LineRow) => (
    <MarkLine submissionId={m.submission_id} row={r} draft={draftOf(r)} notLatest={notLatest} onSaved={set}
      setDraft={(d) => setDrafts((x) => ({ ...x, [r.question_id]: d }))} />);
  const saveBar = (
    <Group gap="xs" data-testid="marks-save-bar">
      <Button size="xs" disabled={(!changed.length || invalid) || !numbersOk} loading={saveAll.isPending} onClick={() => saveAll.mutate()}
        data-testid="marks-save-all">Save all{changed.length ? ` (${changed.length})` : ""}</Button>
      {changed.length > 0 ? <Text size="xs" c="orange" fw={600} data-testid="marks-unsaved">
          Unsaved changes: {changed.length === 1 ? "1 line" : `${changed.length} lines`}{invalid ? " (fix the marks shown in red)" : ""}</Text>
        : allSaved ? <Text size="xs" c="teal" data-testid="marks-all-saved">✓ all saved</Text> : null}
    </Group>
  );
  return (
    <Card withBorder data-testid="marks-card" data-marks-card className="prayoga-noprint">
      {head}
      {!m.latest && !notLatest && (
        <Alert color="orange" p="xs" mb="xs"><Group justify="space-between"><Text size="sm">This is not the student's latest
          submission ({m.n} of {m.m}). The latest is the one to mark, unless you mean this one.</Text>
          <Button size="compact-xs" variant="light" color="orange" onClick={() => setNotLatest(true)} data-testid="mark-anyway">
            Mark this one anyway</Button></Group></Alert>)}
      {editable && <Stack gap="sm">
        {(m.questions ?? []).map((r) => (
          <div key={r.question_id}>
            <Text size="xs" fw={600}>Question {r.number}</Text>
            <Text size="xs" c="dimmed" lineClamp={2}>{r.text}</Text>
            {!!guides[r.question_id] && <GuideBox guide={guides[r.question_id]} number={r.number} />}
            {line(r)}
          </div>))}
        {line(lines[lines.length - 1])}
        {saveBar}
      </Stack>}
      <Text size="xs" c="dimmed" mt="xs">Totals count only the questions with a maximum. Save all saves every changed line at
        once. The student sees the marks and comments once the assignment's marks are released (assignment page); every
        change is logged.</Text>
    </Card>
  );
}

/** The assignment page (teacher, TAs): Release marks… once; then who released them and when. */
export function ReleaseMarks({ a }: { a: AssignmentInfo }) {
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const release = useMutation({ mutationFn: () => post<{ students: number }>(`/assignments/${a.id}/marks/release`),
    onSuccess: (r) => { setAsking(false); notifyOk(`Marks released: ${r.students} student(s) told.`); qc.invalidateQueries({ queryKey: ["assignment", a.id] }); },
    onError: (e) => notifyError(e) });
  if (a.marks_released_at) {
    return <Text size="sm" data-testid="marks-released-line">Marks released{a.marks_released_by ? ` by ${a.marks_released_by}` : ""} on
      {" "}{formatDate(a.marks_released_at, true)}. Changes since are shown to the students, who are told.</Text>;
  }
  return (
    <Group gap="xs">
      <Button size="xs" variant="light" color="indigo" onClick={() => setAsking(true)} data-testid="release-marks">Release marks…</Button>
      <Text size="xs" c="dimmed">Students see no marks until they are released.</Text>
      {asking && (
        <Modal opened onClose={() => setAsking(false)} title={`Release the marks of “${a.title}”?`} centered>
          <Text size="sm">Every student whose submission has marks sees them and the comments on that submission's page, and
            gets a notice (and an e-mail if they keep class e-mails on). Marks can still be changed afterwards; the student is
            told. This is recorded with your name.</Text>
          <Group justify="flex-end" mt="md">
            <Button variant="default" onClick={() => setAsking(false)}>Cancel</Button>
            <Button color="indigo" loading={release.isPending} onClick={() => release.mutate()} data-testid="release-confirm">Release</Button>
          </Group>
        </Modal>
      )}
    </Group>
  );
}
