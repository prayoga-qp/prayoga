// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// An assignment (/assignments/<id>). A student: what to do, Start (their copy of the template's files and set-up) or
// Open my copy, Submit (a read-only snapshot with the results, while the assignment and its class are open; after the
// due date it is marked late), their submissions. The teacher and the TAs: every student's copy, last calculation and
// submissions (removed students marked); the teacher also edits it, opens / closes it and deletes it.
import { fmtMarks, ReleaseMarks } from "./Marks";
import { Alert, Anchor, Badge, Button, Card, Group, Modal, Select, Stack, Table, Text, TextInput, Textarea } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { JobStatusBadge, useKindLabel } from "../../components/Jobs";
import { PageTitle } from "../../components/Layout";
import { Crumbs } from "../../components/Modules";
import { download, formatDate, get, patch, post, type AssignmentInfo, type ClassInfo, type Submission } from "../../lib/api";
import { useMe } from "../../lib/hooks";
import { DeleteWithSubmissionsModal, GrantModal } from "./ClassPage";
import { StatusBadge } from "./Classes";
import { DueDate, DueInput, personLabel, submissionTiming } from "./due";
import { PackageLine } from "./Packages";
import { GUIDES_TO_STUDENTS, type GuidesToStudents } from "../../lib/api";
import { AnswersPanel, KIND_LABEL, QuestionsEditor, StudentAnswersModal, unanswered, useAnswers } from "./Answers";
import { Markdown } from "../../components/Markdown";
import { SimilarAnswers } from "./Similarity";

export function AssignmentPage() {
  const { id = "" } = useParams();
  const q = useQuery({ queryKey: ["assignment", id], queryFn: () => get<AssignmentInfo>(`/assignments/${id}`) });
  const k = useQuery({ queryKey: ["class", q.data?.class_id], queryFn: () => get<ClassInfo>(`/classes/${q.data!.class_id}`),
    enabled: !!q.data });
  if (q.error) return <ErrorBox error={q.error} />;
  const a = q.data;
  if (!a || !k.data) return null;
  const student = k.data.my_role === "student";
  return (
    <Stack>
      <Crumbs items={[{ label: "Classes", to: "/classes" }, { label: k.data.title, to: `/classes/${a.class_id}` },
        { label: a.title }]} />
      <PageTitle title={a.title}>
        <Button variant="default" component={Link} to={`/classes/${a.class_id}`}>{k.data.title}</Button>
      </PageTitle>
      <Group gap="xs">
        <StatusBadge status={a.status} />
        {student && !(a.my_submissions ?? []).length ? <DueDate iso={a.due_at} testId="due" />
          : <Text size="sm" fw={600} data-testid="due">{a.due_at ? `Due ${formatDate(a.due_at, true)}` : "No due date"}</Text>}
        {!student && <Text size="sm" c="dimmed" data-testid="submitted-count">
          {a.submitted ?? 0} of {a.students_total ?? k.data.students} submitted</Text>}
        {k.data.status !== "open" && <Badge variant="light" color="gray">class {k.data.status}</Badge>}
      </Group>
      {a.description && <Card withBorder><Text size="sm" style={{ whiteSpace: "pre-wrap" }}>{a.description}</Text></Card>}
      {student ? <StudentView a={a} k={k.data} /> : <StaffView a={a} k={k.data} />}
      <DueHistory a={a} />
    </Stack>
  );
}

/** The due date's changes (from the audit log), when it has moved. */
function DueHistory({ a }: { a: AssignmentInfo }) {
  const rows = a.due_history ?? [];
  if (!rows.length) return null;
  const d = (x: string | null) => (x ? formatDate(x, true) : "none");
  return (
    <Card withBorder data-testid="due-history">
      <Text fw={600} size="sm" mb={4}>Due date changes</Text>
      {rows.map((c, i) => (
        <Text key={i} size="xs" c="dimmed">{formatDate(c.at, true)}{c.by ? ` · ${c.by}` : ""}: {d(c.from)} → {d(c.to)}</Text>
      ))}
    </Card>
  );
}

function SubmissionLine({ s, n, due }: { s: Submission; n: number; due: string | null }) {
  const timing = submissionTiming(s, due);
  const moved = timing.includes("due date then");
  return (
    <Group gap="xs">
      {s.project_id ? <Anchor component={Link} to={`/projects/${s.project_id}`} size="sm">Submission {n}</Anchor>
        : <Text size="sm">Submission {n}</Text>}
      <Text size="xs" c="dimmed">{formatDate(s.submitted_at, true)}</Text>
      {moved ? <Text size="xs" c={s.late ? "orange" : "teal"} data-testid="submission-timing">{timing}</Text>
        : s.late && <Badge size="xs" color="orange" variant="light">late</Badge>}
      {s.student_removed && <Badge size="xs" color="gray" variant="light">student removed</Badge>}
      {s.note && <Text size="xs" c="dimmed">“{s.note}”</Text>}
      {s.marks && <Badge size="xs" variant="light" color="indigo" data-testid={`submission-marks-${s.id}`}>
        marks {fmtMarks(s.marks.total)} / {fmtMarks(s.marks.max_total)}</Badge>}
    </Group>
  );
}

function StudentView({ a, k }: { a: AssignmentInfo; k: ClassInfo }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [submitting, setSubmitting] = useState(false);
  const working = a.status === "open" && k.status === "open";
  const start = useMutation({
    mutationFn: () => post<{ id: string }>(`/assignments/${a.id}/start`),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["assignment", a.id] }); qc.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/projects/${p.id}`); },
    onError: (e) => notifyError(e),
  });
  const subs = a.my_submissions ?? [];
  const [views, setViews] = useState(false);
  return (
    <Stack>
      <Card withBorder data-testid="my-work">
        {a.my_copy ? (
          <Group justify="space-between">
            <Text size="sm">Your copy: <Anchor component={Link} to={`/projects/${a.my_copy.id}`} data-testid="open-copy">{a.my_copy.name}</Anchor></Text>
            {working && <Button onClick={() => setSubmitting(true)} data-testid="submit">Submit</Button>}
          </Group>
        ) : working ? (
          <Group justify="space-between">
            <Text size="sm">Start makes your own copy of the assignment's files and set-up.</Text>
            <Button onClick={() => start.mutate()} loading={start.isPending} data-testid="start">Start</Button>
          </Group>
        ) : <Text size="sm" c="dimmed">This assignment is {a.status === "open" ? `in a ${k.status} class` : a.status}.</Text>}
      </Card>
      <Card withBorder>
        <Group gap="xs" mb={4}><Text fw={600} size="sm">Your submissions</Text>
          {a.marks_released_at && <Badge size="xs" variant="light" color="indigo" data-testid="marks-released-note">marks released</Badge>}</Group>
        {!subs.length ? <Text size="sm" c="dimmed">None yet.</Text>
          : subs.map((s, i) => <SubmissionLine key={s.id} s={s} n={subs.length - i} due={a.due_at} />)}
        {!!subs.length && <Text size="xs" c="dimmed" mt={4}>The latest counts. Each is a read-only snapshot with its results.</Text>}
        {a.my_copy && <Group mt="xs"><Button size="compact-xs" variant="subtle" onClick={() => setViews(true)}
          data-testid="my-views">Who has looked at my work</Button></Group>}
      </Card>
      {views && <ViewsModal assignmentId={a.id} onClose={() => setViews(false)} />}
      {!!a.questions?.length && (a.my_copy || !working) && <>
        <Text fw={600}>Questions and your answers</Text>
        <AnswersPanel assignmentId={a.id} editable={working} />
        {working && <Text size="xs" c="dimmed">Saved as you type. Your answers go with your project when you submit.</Text>}
      </>}
      {!!a.questions?.length && !a.my_copy && working && <Text size="sm" c="dimmed">Start the assignment to answer its
        {" "}{a.questions.length} question{a.questions.length === 1 ? "" : "s"}.</Text>}
      {submitting && <SubmitModal a={a} onClose={() => setSubmitting(false)} />}
    </Stack>
  );
}

function SubmitModal({ a, onClose }: { a: AssignmentInfo; onClose: () => void }) {
  const [note, setNote] = useState("");
  const qc = useQueryClient();
  const late = !!a.due_at && new Date(a.due_at).getTime() < Date.now();
  const missing = unanswered(useAnswers(a.id, !!a.questions?.length).data);
  const go = useMutation({
    mutationFn: () => post<Submission>(`/assignments/${a.id}/submit`, { note }),
    onSuccess: (s) => { notifyOk(s.late ? "Submitted (late)." : "Submitted."); qc.invalidateQueries({ queryKey: ["assignment", a.id] }); onClose(); },
  });
  return (
    <Modal opened onClose={onClose} title="Submit" centered>
      <Stack>
        <Text size="sm">A read-only snapshot of your copy as it is now, with its results, goes to your teacher. You can keep
          working and submit again; the latest counts.</Text>
        {late && <Alert color="orange" p="xs"><Text size="sm">The due date has passed: this submission is marked late.</Text></Alert>}
        {!!missing.length && <Alert color="yellow" p="xs" data-testid="submit-checklist"><Text size="sm">
          {missing.length === 1 ? `Question ${missing[0]} has` : `Questions ${missing.join(", ")} have`} no answer yet, or
          not the frozen output the question asks for. You can still submit.</Text></Alert>}
        <Textarea label="Note (optional)" value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} />
        <ErrorBox error={go.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => go.mutate()} loading={go.isPending} data-testid="submit-confirm">Submit</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function StaffView({ a, k }: { a: AssignmentInfo; k: ClassInfo }) {
  const { data: me } = useMe();
  const label = useKindLabel();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [granting, setGranting] = useState<number | null>(null);
  const canGrant = k.can.grant && k.status !== "closed";
  const setStatus = useMutation({
    mutationFn: (status: string) => patch(`/assignments/${a.id}`, { status }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["assignment", a.id] }); qc.invalidateQueries({ queryKey: ["class", a.class_id] }); },
    onError: (e) => notifyError(e),
  });
  const teacher = k.can.manage_assignments;
  const total = a.submissions ?? 0;
  const [reading, setReading] = useState<{ user_id: number; name: string } | null>(null);
  const [preview, setPreview] = useState(false);
  return (
    <Stack>
      {a.package && <PackageLine p={a.package} />}
      <QuestionsEditor a={a} canEdit={teacher} />
      {!!a.questions?.length && <GuidesSetting a={a} canEdit={teacher} />}
      <Group>
        <Text size="sm">Template: {a.template
          ? <Anchor component={Link} to={`/projects/${a.template.id}`}>{a.template.name}</Anchor> : "gone"}</Text>
        {teacher && <>
          {a.status === "draft" && <Button size="xs" onClick={() => setStatus.mutate("open")} data-testid="assignment-open">Open</Button>}
          {a.status === "open" && <Button size="xs" color="dark" variant="light" onClick={() => setStatus.mutate("closed")}
            data-testid="assignment-close">Close</Button>}
          {a.status === "closed" && <Button size="xs" variant="light" onClick={() => setStatus.mutate("open")}>Open again</Button>}
          <Button size="xs" variant="default" onClick={() => setEditing(true)}>Edit</Button>
        </>}
        {(teacher || me?.role === "admin") && (!total || me?.role === "admin") && (
          <Button size="xs" variant="subtle" color="red" onClick={() => setDeleting(true)} data-testid="assignment-delete">Delete…</Button>)}
        {teacher && !!total && me?.role !== "admin" && <Text size="xs" c="dimmed">With submissions it can only be closed.</Text>}
        <Button size="xs" variant="default" data-testid="marks-sheet" onClick={() => download(`/assignments/${a.id}/marks.csv`,
          `${a.title.replace(/[^A-Za-z0-9._-]+/g, "_")}_marks.csv`).catch(notifyError)}>Marks sheet (CSV)</Button>
        {!!a.questions?.length && <Button size="xs" variant="default" data-testid="answers-csv" onClick={() => download(
          `/assignments/${a.id}/answers.csv`, `${a.title.replace(/[^A-Za-z0-9._-]+/g, "_")}_answers.csv`).catch(notifyError)}>
          Answers & frozen values (CSV)</Button>}
        <Button size="xs" variant="default" onClick={() => setPreview(true)} data-testid="preview-student">Preview as student</Button>
      </Group>
      <ReleaseMarks a={a} />
      <SimilarAnswers a={a} k={k} />
      <Table striped withTableBorder fz="sm" data-testid="assignment-students">
        <Table.Thead><Table.Tr><Table.Th>Roll</Table.Th><Table.Th>Student</Table.Th><Table.Th>Copy</Table.Th><Table.Th>Last calculation</Table.Th>
          <Table.Th>Submissions (newest first)</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {(a.students ?? []).map((r) => (
            <Table.Tr key={r.user_id}>
              <Table.Td><Text size="xs">{r.roll_number || "-"}</Text></Table.Td>
              <Table.Td>{personLabel(r.name, r.email).main}
                {r.status === "removed" && <Badge ml={4} size="xs" color="gray" variant="light">removed</Badge>}
                {personLabel(r.name, r.email).sub && <Text size="xs" c="dimmed">{r.email}</Text>}
                {!!a.questions?.length && <Button size="compact-xs" variant="subtle" px={0} mr="xs"
                  onClick={() => setReading({ user_id: r.user_id, name: personLabel(r.name, r.email).main })}
                  data-testid={`answers-${r.user_id}`}>Answers</Button>}
                {canGrant && r.status === "active" && <Button size="compact-xs" variant="subtle" px={0}
                  onClick={() => setGranting(r.user_id)} data-testid={`grant-${r.user_id}`}>Grant example…</Button>}</Table.Td>
              <Table.Td>{r.copy ? <Anchor component={Link} to={`/projects/${r.copy.id}`} size="sm">open</Anchor>
                : <Text size="xs" c="dimmed">{r.status === "removed" ? "-" : "not started"}</Text>}</Table.Td>
              <Table.Td>{r.last_job ? <Group gap={4}><Text size="xs">{label(r.last_job.kind)}</Text>
                <JobStatusBadge status={r.last_job.status} /></Group> : "-"}</Table.Td>
              <Table.Td>{r.submissions.length ? r.submissions.map((s, i) =>
                <SubmissionLine key={s.id} s={s} n={r.submissions.length - i} due={a.due_at} />) : <Text size="xs" c="dimmed">none</Text>}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {editing && <EditAssignmentModal a={a} onClose={() => setEditing(false)} />}
      {preview && <StudentPreview a={a} k={k} onClose={() => setPreview(false)} />}
      {reading && <StudentAnswersModal assignmentId={a.id} student={reading} onClose={() => setReading(null)} />}
      {granting !== null && <GrantModal k={k} preset={granting} onClose={() => { setGranting(null);
        qc.invalidateQueries({ queryKey: ["class", a.class_id] }); }} />}
      {deleting && <DeleteWithSubmissionsModal what="assignment" title={a.title} total={total} path={`/assignments/${a.id}`}
        onClose={() => setDeleting(false)} after={`/classes/${a.class_id}`} />}
    </Stack>
  );
}

function toLocal(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function EditAssignmentModal({ a, onClose }: { a: AssignmentInfo; onClose: () => void }) {
  const [title, setTitle] = useState(a.title);
  const [description, setDescription] = useState(a.description);
  const [due, setDue] = useState(toLocal(a.due_at));
  const [dueOk, setDueOk] = useState(true);
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: () => patch(`/assignments/${a.id}`, { title, description,
      ...(due ? { due_at: new Date(due).toISOString() } : { clear_due: true }) }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["assignment", a.id] }); onClose(); },
  });
  return (
    <Modal opened onClose={onClose} title="Edit the assignment" centered size="lg">
      <Stack>
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
        <Textarea label="What to do" value={description} onChange={(e) => setDescription(e.currentTarget.value)} autosize minRows={3} />
        <DueInput value={due} onChange={setDue} onValid={setDueOk}
          description="Empty: no due date. Later submissions are marked late." />
        <ErrorBox error={save.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!dueOk} data-testid="assignment-save">Save</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** For the student: who of the staff (or an administrator) opened or downloaded their copy or submissions, and when. */
function ViewsModal({ assignmentId, onClose }: { assignmentId: string; onClose: () => void }) {
  const q = useQuery({ queryKey: ["views", assignmentId],
    queryFn: () => get<{ at: string; who: string; role: string; what: string; project_id: string; submission: number | null }[]>(
      `/assignments/${assignmentId}/views`) });
  const WHAT: Record<string, string> = { open: "opened", download: "downloaded", answers: "read the answers of",
    attachment: "opened a frozen output of", view: "opened" };
  return (
    <Modal opened onClose={onClose} title="Who has looked at my work" size="lg" centered>
      <ErrorBox error={q.error} />
      {q.data && !q.data.length && <Text size="sm" c="dimmed">Nobody has opened your copy or your submissions yet.</Text>}
      {!!q.data?.length && (
        <Table fz="xs" data-testid="views-table">
          <Table.Tbody>
            {q.data.map((v, i) => (
              <Table.Tr key={i}><Table.Td>{formatDate(v.at, true)}</Table.Td><Table.Td>{v.who} ({v.role})</Table.Td>
                <Table.Td>{WHAT[v.what] ?? v.what} {v.submission ? `submission ${v.submission}` : "your copy"}</Table.Td></Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      <Text size="xs" c="dimmed" mt="sm">Your teacher and TAs can look at your work for the course; each look is recorded.
        Looks within ten minutes count once.</Text>
    </Modal>
  );
}

/** "Preview as student": the assignment as a student sees it - title, due date, description, the questions with empty
 *  answer boxes - with nothing that works (no Start, Submit, saving or freezing). */
function StudentPreview({ a, k, onClose }: { a: AssignmentInfo; k: ClassInfo; onClose: () => void }) {
  return (
    <Modal opened onClose={onClose} title={`Preview as student: ${a.title}`} size="xl" centered>
      <Stack data-testid="student-preview">
        <Alert color="blue" p="xs"><Text size="xs">What a student of “{k.title}” sees{a.status === "draft"
          ? " once you open the assignment (drafts are hidden from students)" : ""}. Nothing here can be changed.</Text></Alert>
        <Group gap="xs"><StatusBadge status={a.status === "draft" ? "open" : a.status} /><DueDate iso={a.due_at} /></Group>
        {a.description && <Card withBorder><Text size="sm" style={{ whiteSpace: "pre-wrap" }}>{a.description}</Text></Card>}
        <Card withBorder><Group justify="space-between"><Text size="sm">Start makes your own copy of the assignment's files
          and set-up.</Text><Button disabled>Start</Button></Group></Card>
        {(a.questions ?? []).map((q) => (
          <Card withBorder key={q.id} data-testid={`preview-q-${q.number}`}>
            <Text fw={700} size="sm">Question {q.number} <Text span size="xs" c="dimmed" fw={400}>answer with
              {" "}{q.kinds.map((x) => KIND_LABEL[x]).join(", ")}{q.marks != null ? ` · ${q.marks} marks` : ""}</Text></Text>
            <Markdown source={q.text} math />
            <Textarea mt="xs" readOnly autosize minRows={2} placeholder="Your answer (Markdown; LaTeX between $...$)" />
            {q.kinds.some((x) => x !== "text") && <Group mt="xs"><Button size="xs" variant="light" color="indigo" disabled>
              Freeze & Attach…</Button></Group>}
          </Card>
        ))}
      </Stack>
    </Modal>
  );
}

/** Whether students see the marking guides on their own submission page (and its print): never (the default), after
 *  the marks are released, or always. The teacher sets it (logged); TAs see it. */
function GuidesSetting({ a, canEdit }: { a: AssignmentInfo; canEdit: boolean }) {
  const qc = useQueryClient();
  const value = a.guides_to_students ?? "never";
  const set = useMutation({ mutationFn: (v: GuidesToStudents) => patch(`/assignments/${a.id}`, { guides_to_students: v }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["assignment", a.id] }); notifyOk("Saved."); },
    onError: (e) => notifyError(e) });
  const label = GUIDES_TO_STUDENTS.find((x) => x.value === value)?.label ?? value;
  return (
    <Group gap="xs" data-testid="guides-setting">
      <Text size="sm">Show marking guides to students:</Text>
      {canEdit ? <Select size="xs" w={260} allowDeselect={false} value={value} data={GUIDES_TO_STUDENTS}
          onChange={(v) => v && set.mutate(v as GuidesToStudents)} data-testid="guides-to-students" />
        : <Text size="sm" fw={600}>{label}</Text>}
      <Text size="xs" c="dimmed">under each question of their own submission (and its print)</Text>
    </Group>
  );
}
