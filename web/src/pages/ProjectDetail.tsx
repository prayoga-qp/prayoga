// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { ActionIcon, Alert, Anchor, Badge, Button, Card, Drawer, Group, Menu, Modal, Progress, Stack, Table, Text, TextInput, Tooltip } from "@mantine/core";
import { Dropzone } from "@mantine/dropzone";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../components/Errors";
import { JobsTable } from "../components/Jobs";
import { PageTitle } from "../components/Layout";
import { SubmissionMarksCard } from "./classes/Marks";
import { del, download, formatBytes, formatDate, get, patch, uploadFile, type AssignmentInfo, type Job, type ProjectDetail as PD, type StoredFile } from "../lib/api";
import { AnswersPanel, RunsList, SubmittedAnswers, useAnswers } from "./classes/Answers";
import { FreezeContext } from "./classes/FreezeHere";
import { useMe } from "../lib/hooks";
import { Crumbs, ModuleBadge } from "../components/Modules";
import { moduleOfProduct, modulePath, RETIRED_PRODUCTS } from "../lib/modules";
import { accessOf, ProjectAccessContext, roleNote } from "../lib/projectAccess";
import { RoleBadge, ShareDialog, ViewOnlyNote } from "../components/Sharing";
import { NegfWorkspace } from "./negf/NegfWorkspace";
import { PropertiesWorkspace } from "./properties/PropertiesWorkspace";
import { DftWorkspace } from "./dft/DftWorkspace";
import { SkfitterWorkspace } from "./skfitter/SkfitterWorkspace";
import { WannierWorkspace } from "./wannier/WannierWorkspace";

/** A submitted snapshot's header: "Submitted by <name> (<e-mail>) · <when> · submission n of m · on time / late
 *  (due <date then>)", the note, and the ways on: the assignment, the student's working copy, their other submissions. */
export function SnapshotHeader({ project: p }: { project: PD }) {
  const s = p.submission;
  if (!s) return null;
  const who = s.mine ? "you" : `${s.student}${s.email ? ` (${s.email})` : ""}`;
  const due = s.due_at ? ` (due ${formatDate(s.due_at, true)})` : "";
  return (<>
    <PrintCover s={s} />
    <Alert color="gray" p="sm" data-testid="snapshot-header" className="prayoga-noprint">
      <Group justify="flex-end" mb={-8} className="prayoga-noprint"><Button size="compact-xs" variant="subtle"
        onClick={() => window.print()} data-testid="snapshot-print">Print / save as PDF</Button></Group>
      <Text size="sm" data-testid="snapshot-line">Submitted by <b>{who}</b> · {formatDate(s.submitted_at, true)} ·
        submission {s.n} of {s.m} · <Text span size="sm" c={s.late ? "orange" : "teal"} fw={600}>{s.late ? "late" : "on time"}</Text>{due}
        {s.student_removed && <Text span ml={6} size="xs" c="dimmed" fw={600}>(student removed)</Text>}</Text>
      {s.note && <Text size="sm" mt={4} style={{ whiteSpace: "pre-wrap" }} data-testid="snapshot-note-text">“{s.note}”</Text>}
      <Group gap="md" mt={6}>
        <Anchor component={Link} to={`/assignments/${s.assignment_id}`} size="sm">{s.assignment}</Anchor>
        {s.copy_id && <Anchor component={Link} to={`/projects/${s.copy_id}`} size="sm" data-testid="snapshot-copy">
          {s.mine ? "your working copy" : "the student's working copy"}</Anchor>}
        {s.others.map((o) => <Anchor key={o.project_id} component={Link} to={`/projects/${o.project_id}`} size="sm">
          submission {o.n}{o.late ? " (late)" : ""}</Anchor>)}
      </Group>
      <Text size="xs" c="dimmed" mt={4}>Read-only for everyone; the teacher and the TAs see it.</Text>
    </Alert>
  </>);
}

/** The first lines of a printed submission (only in print): who - by name and roll number, whoever prints it - the
 *  class, the assignment, which submission, when, on time or late; the answers follow on the same page. */
export function PrintCover({ s }: { s: NonNullable<PD["submission"]> }) {
  const row = (label: string, value: React.ReactNode, id: string) => (
    <tr><td style={{ paddingRight: 16, color: "#555" }}>{label}</td><td data-testid={`cover-${id}`}><b>{value}</b></td></tr>);
  return (
    <div className="prayoga-print-only" data-testid="print-cover">
      <h1 style={{ fontSize: 20, margin: "0 0 8px" }}>{s.assignment} — submission {s.n} of {s.m}</h1>
      <table style={{ borderCollapse: "collapse", fontSize: 13, marginBottom: 12 }}><tbody>
        {row("Student", s.student, "student")}
        {row("Roll number", s.roll_number || "-", "roll")}
        {row("Class", s.class_title, "class")}
        {row("Assignment", s.assignment, "assignment")}
        {row("Submission", `${s.n} of ${s.m}`, "n")}
        {row("Submitted", formatDate(s.submitted_at, true), "submitted")}
        {row("Due", s.due_at ? formatDate(s.due_at, true) : "no due date", "due")}
        {row("", s.late ? "late" : "on time", "late")}
        {s.note ? row("Note", `“${s.note}”`, "note") : null}
      </tbody></table>
    </div>
  );
}

/** A student's own copy of an open assignment with questions: the plots, values and table cells offer Freeze & attach
 *  (FreezeHere.tsx); everywhere else nothing changes. */
function FreezeScope({ project: p, owner, children }: { project: PD; owner: boolean; children: React.ReactNode }) {
  const mine = owner && !!p.assignment_id && !p.frozen_at;
  const a = useQuery({ queryKey: ["assignment", p.assignment_id], enabled: mine,
    queryFn: () => get<AssignmentInfo>(`/assignments/${p.assignment_id}`) });
  const k = useQuery({ queryKey: ["class", a.data?.class_id], enabled: mine && !!a.data,
    queryFn: () => get<{ status: string }>(`/classes/${a.data!.class_id}`) });
  const open = mine && a.data?.status === "open" && k.data?.status === "open" && !!a.data?.questions?.length;
  if (!open) return <>{children}</>;
  return <FreezeContext.Provider value={{ assignmentId: a.data!.id, questions: a.data!.questions! }}>{children}</FreezeContext.Provider>;
}

/** On a student's own copy: frozen outputs that may be out of date (the set-up saved again, or a newer run). */
export function RefreezeBanner({ assignmentId, onOpen }: { assignmentId: string; onOpen: () => void }) {
  const q = useAnswers(assignmentId);
  const n = (q.data ?? []).reduce((k, e) => k + e.attachments.filter((a) => a.stale?.length).length, 0);
  if (!n) return null;
  return (
    <Alert color="yellow" p="xs" data-testid="refreeze-banner"><Group justify="space-between">
      <Text size="sm">{n} frozen output{n === 1 ? " was" : "s were"} made before your latest changes or runs: re-freeze if
        your answers should use the newer results.</Text>
      <Button size="compact-xs" variant="light" color="yellow" onClick={onOpen}>Questions</Button></Group></Alert>
  );
}

/** What a submission keeps besides the files: the answers (with frozen outputs) and the runs until then. */
export function SnapshotAnswers({ project: p }: { project: PD }) {
  const s = p.submission;
  if (!s) return null;
  return (
    <Stack gap="sm">
      {!!s.answers?.length && <SubmittedAnswers answers={s.answers} guides={s.marking_guides}
        printGuides={!!s.guides_shown_to_students} />}
      {s.submission_id != null && <SubmissionMarksCard submissionId={s.submission_id} guides={s.marking_guides} />}
      {s.runs && <RunsList runs={s.runs} />}
    </Stack>
  );
}

/** The questions beside the workspace of a student's own copy (an open side panel; answers autosaved). */
export function QuestionsDrawer({ project: p, opened, onClose }: { project: PD; opened: boolean; onClose: () => void }) {
  const a = useQuery({ queryKey: ["assignment", p.assignment_id], queryFn: () => get<AssignmentInfo>(`/assignments/${p.assignment_id}`),
    enabled: !!p.assignment_id });
  const k = useQuery({ queryKey: ["class", a.data?.class_id], queryFn: () => get<{ status: string }>(`/classes/${a.data!.class_id}`),
    enabled: !!a.data });
  const editable = a.data?.status === "open" && k.data?.status === "open";
  return (
    <Drawer opened={opened} onClose={onClose} position="right" size={460} withOverlay={false} lockScroll={false}
      trapFocus={false} closeOnClickOutside={false} title={a.data ? `Questions: ${a.data.title}` : "Questions"}
      data-testid="questions-drawer">
      {a.data && <AnswersPanel assignmentId={a.data.id} editable={editable} />}
      <Text size="xs" c="dimmed" mt="sm">Saved as you type; Submit is on <Anchor component={Link} to={`/assignments/${p.assignment_id}`}
        size="xs">the assignment page</Anchor>.</Text>
    </Drawer>
  );
}

/** A student's copy of an assignment, or a submitted snapshot of one: say so, and link the assignment. */
/** Classes › <class> › <assignment> (a class's pages, a student's copy and a submission: everyone the same). */
export function classTrail(t: NonNullable<PD["assignment_trail"]>) {
  return [{ label: "Classes", to: "/classes" }, { label: t.class_title, to: `/classes/${t.class_id}` },
    { label: t.assignment_title, to: `/assignments/${t.assignment_id}` }];
}

export function AssignmentNote({ project: p }: { project: PD }) {
  if (!p.assignment_id || p.submission) return null;
  const t = p.assignment_trail;
  const link = <Anchor component={Link} to={`/assignments/${p.assignment_id}`} size="sm">{t
    ? `“${t.assignment_title}”` : "the assignment"}</Anchor>;
  return p.frozen_at ? (
    <Alert color="gray" p="xs" data-testid="snapshot-note"><Text size="sm">A submitted snapshot ({formatDate(p.frozen_at, true)}):
      read-only, for the teacher and the TAs. Back to {link}.</Text></Alert>
  ) : (
    <Alert color="blue" p="xs" data-testid="assignment-copy-note"><Text size="sm">{t && <>
      <Anchor component={Link} to="/classes" size="sm">Classes</Anchor> › <Anchor component={Link} to={`/classes/${t.class_id}`}
        size="sm">{t.class_title}</Anchor> › {link}. </>}Your copy of an assignment: the teacher and
      the TAs can look at it; it cannot be shared. Submit it on {t ? "the assignment's page" : link}.</Text></Alert>
  );
}

export function ProjectDetail() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["project", id], queryFn: () => get<PD>(`/projects/${id}`),
    refetchInterval: (s) => (s.state.data?.jobs.some((j) => j.status === "queued" || j.status === "running") ? 3000 : false) });
  const [renaming, setRenaming] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [asking, setAsking] = useState(false);
  const { data: me } = useMe();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["project", id] });
    qc.invalidateQueries({ queryKey: ["projects"] });
    qc.invalidateQueries({ queryKey: ["me"] });
  };
  const remove = useMutation({
    mutationFn: () => del(`/projects/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["me"] });
      notifyOk("Project deleted.");
      nav("/projects");
    },
    onError: (e) => notifyError(e),
  });
  const snapTitle = q.data?.submission?.title;
  useEffect(() => {
    if (!snapTitle) return;
    const was = document.title;
    document.title = `${snapTitle} · PRAYOGA`;
    return () => { document.title = was; };
  }, [snapTitle]);
  if (q.error) return <ErrorBox error={q.error} />;
  const p = q.data;
  if (!p) return null;
  const mod = moduleOfProduct(p.product);
  const access = accessOf(p);
  const meId = me?.id;
  const shared = access.role !== undefined && access.role !== "owner";

  return (
    <Stack>
      <div className={p.submission ? "prayoga-noprint" : undefined}>
        <Crumbs items={p.assignment_trail ? [...classTrail(p.assignment_trail),
            { label: p.submission ? `submission ${p.submission.n}` : "my copy" }]
          : [{ label: "Home", to: "/" },
          ...(mod ? [{ label: mod.name, to: modulePath(mod.slug) }] : [{ label: "Projects", to: "/projects" }]), { label: p.name }]} />
        <PageTitle title={p.submission?.title ?? p.name}>
          <ModuleBadge product={p.product} size="lg" />
          {shared && <RoleBadge role={access.role ?? "read-only"} />}
          {access.role !== null && !p.submission && (
            <Button variant="default" onClick={() => setSharing(true)} data-testid="share-button">
              {access.can("manage_members") ? "Share" : "Members"}</Button>
          )}
        {p.assignment_id && !p.frozen_at && access.role === "owner" && (
          <Button variant={asking ? "filled" : "light"} onClick={() => setAsking((v) => !v)} data-testid="questions-toggle">
            Questions</Button>)}
        <Button variant="default" onClick={() => download(`/projects/${p.id}/archive`, `${p.name}.zip`).catch(notifyError)}
          disabled={!p.files.some((f) => f.status === "ready")}>
          Download as zip
        </Button>
        {(access.can("rename") || access.can("delete_project")) && (
          <Menu position="bottom-end">
            <Menu.Target><Button variant="default">More</Button></Menu.Target>
            <Menu.Dropdown>
              {access.can("rename") && <Menu.Item onClick={() => setRenaming(true)}>Rename</Menu.Item>}
              {access.can("delete_project") && <Menu.Item color="red" onClick={() => setConfirming(true)}>Delete project</Menu.Item>}
            </Menu.Dropdown>
          </Menu>
        )}
        </PageTitle>
      </div>
      <RenameModal project={p} opened={renaming} onClose={() => setRenaming(false)} onDone={refresh} />
      <ShareDialog project={p} opened={sharing} onClose={() => setSharing(false)} />
      <ViewOnlyNote project={p} />
      <AssignmentNote project={p} />
      <SnapshotHeader project={p} />
      <SnapshotAnswers project={p} />
      {p.assignment_id && !p.frozen_at && access.role === "owner" && <RefreezeBanner assignmentId={p.assignment_id} onOpen={() => setAsking(true)} />}
      {p.assignment_id && !p.frozen_at && access.role === "owner" && <QuestionsDrawer project={p} opened={asking} onClose={() => setAsking(false)} />}
      <Modal opened={confirming} onClose={() => setConfirming(false)} title={`Delete "${p.name}"?`} centered>
        <Text size="sm">This deletes the project and its {p.files.length} file(s) for good. Calculations stay in your job list.</Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setConfirming(false)}>Keep</Button>
          <Button color="red" loading={remove.isPending} onClick={() => remove.mutate()}>Delete</Button>
        </Group>
      </Modal>

      {RETIRED_PRODUCTS[p.product] && (
        <Alert color="gray" title="This module is not in this version">
          {RETIRED_PRODUCTS[p.product]} is not part of this version of PRAYOGA. The project's files and calculations
          stay listed below; they can be downloaded or deleted.
        </Alert>
      )}
      <ProjectAccessContext.Provider value={access}>
      <FreezeScope project={p} owner={access.role === "owner"}>
      <div className={p.submission ? "prayoga-noprint" : undefined}>
      {p.product === "skfitter" && <SkfitterWorkspace project={p} />}
      {p.product === "negf" && <NegfWorkspace project={p} />}
      {p.product === "dft" && <DftWorkspace project={p} />}
      {p.product === "properties" && <PropertiesWorkspace project={p} />}
      {p.product === "wannier" && <WannierWorkspace project={p} />}
      </div>
      </FreezeScope>
      </ProjectAccessContext.Provider>

      <Card withBorder>
        <Text fw={600} mb="xs">Files</Text>
        {access.can("upload") && <Uploader projectId={p.id} onDone={refresh} />}
        <FilesTable files={p.files} onChange={refresh} mayDelete={(f) => access.can(f.kind === "result" ? "delete_result" : "delete_input")
          || (access.role === "editor" && f.owner_id === meId)} note={roleNote(access, "delete_input")} />
      </Card>

      <Card withBorder>
        <Text fw={600} mb="xs">Calculations</Text>
        <JobsTable jobs={p.jobs as Job[]} showProject={false} showStarter={shared || new Set(p.jobs.map((j) => j.owner_id)).size > 1} />
      </Card>
    </Stack>
  );
}

function RenameModal({ project, opened, onClose, onDone }: { project: PD; opened: boolean; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(project.name);
  const m = useMutation({ mutationFn: () => patch(`/projects/${project.id}`, { name }), onSuccess: () => { onDone(); onClose(); } });
  return (
    <Modal opened={opened} onClose={onClose} title="Rename project" centered>
      <Stack>
        <TextInput value={name} onChange={(e) => setName(e.currentTarget.value)} maxLength={120} data-autofocus />
        <ErrorBox error={m.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => m.mutate()} loading={m.isPending} disabled={!name.trim()}>Save</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function Uploader({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  const { data: me } = useMe();
  const [items, setItems] = useState<{ name: string; progress: number }[]>([]);
  const [error, setError] = useState<unknown>(null);
  const maxMb = Number(me?.limits["storage.max_upload_mb"] ?? 0);

  const onDrop = async (files: File[]) => {
    setError(null);
    for (const f of files) {
      setItems((it) => [...it, { name: f.name, progress: 0 }]);
      try {
        await uploadFile(projectId, f, (fr) => setItems((it) => it.map((x) => (x.name === f.name ? { ...x, progress: fr } : x))));
        notifyOk(`${f.name} uploaded.`);
      } catch (e) {
        setError(e);
      } finally {
        setItems((it) => it.filter((x) => x.name !== f.name));
        onDone();
      }
    }
  };

  return (
    <Stack gap="xs" mb="sm">
      <Dropzone onDrop={onDrop} multiple>
        <Group justify="center" mih={70}>
          <Stack gap={0} align="center">
            <Text>Drop files here, or click to choose</Text>
            <Text size="xs" c="dimmed">Up to {maxMb >= 1024 ? `${maxMb / 1024} GB` : `${maxMb} MB`} per file on your plan</Text>
          </Stack>
        </Group>
      </Dropzone>
      {items.map((it) => (
        <Group key={it.name} gap="xs" wrap="nowrap">
          <Text size="sm" w={200} truncate>{it.name}</Text>
          <Progress value={it.progress * 100} style={{ flex: 1 }} aria-label={`Uploading ${it.name}`} />
        </Group>
      ))}
      <ErrorBox error={error} />
    </Stack>
  );
}

function FilesTable({ files, onChange, mayDelete = () => true, note }: { files: StoredFile[]; onChange: () => void;
  mayDelete?: (f: StoredFile) => boolean; note?: string | null }) {
  const remove = useMutation({ mutationFn: (id: string) => del(`/files/${id}`), onSuccess: onChange, onError: (e) => notifyError(e) });
  if (!files.length) return <Text c="dimmed" size="sm">No files yet.</Text>;
  return (
    <Table.ScrollContainer minWidth={600}>
      <Table verticalSpacing="xs">
        <Table.Thead>
          <Table.Tr><Table.Th>Name</Table.Th><Table.Th>Type</Table.Th><Table.Th>Size</Table.Th><Table.Th>Added</Table.Th>
            <Table.Th>Deleted after</Table.Th><Table.Th /></Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {files.map((f) => (
            <Table.Tr key={f.id}>
              <Table.Td>
                {f.status === "ready"
                  ? <Anchor component="button" onClick={() => download(`/files/${f.id}/download`, f.name).catch(notifyError)}>{f.name}</Anchor>
                  : <Text c="dimmed" size="sm">{f.name} (upload not finished)</Text>}
              </Table.Td>
              <Table.Td><Badge variant="dot" color={f.kind === "result" ? "teal" : f.kind === "copy" ? "grape" : "blue"}>
                {f.kind === "result" ? "Result" : f.kind === "copy" ? "Copy" : "Upload"}</Badge></Table.Td>
              <Table.Td>{formatBytes(f.size)}</Table.Td>
              <Table.Td>{formatDate(f.created_at)}</Table.Td>
              <Table.Td>{formatDate(f.expires_at)}</Table.Td>
              <Table.Td>
                {mayDelete(f) ? (
                  <Tooltip label="Delete file">
                    <ActionIcon variant="subtle" color="red" aria-label={`Delete ${f.name}`} onClick={() => remove.mutate(f.id)}>✕</ActionIcon>
                  </Tooltip>
                ) : note ? <Tooltip label={note}><Text size="xs" c="dimmed">-</Text></Tooltip> : null}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}
