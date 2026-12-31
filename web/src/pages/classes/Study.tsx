// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The research study (classes A7d; a per-class switch since 14 Dec 2026): on a student's class page, the study banner
// with the information sheet, the ethics approval and the consent choice (unticked, withdrawable) - only while the
// study is on in the class; for the teacher and TAs a line saying it is on (the teacher can ask for it); and the Study
// page (/study) of coordinators and admins: the studies (wording, approval and renewals, information sheet), the
// classes a coordinator is assigned to (study, arm, the switch), each student's choice and pseudonym, Release after
// final grades, the pseudonymised exports (per class, or the study's by arm) and the key.
import { Alert, Anchor, Badge, Button, Card, Checkbox, FileInput, Group, List, Modal, Select, SimpleGrid, Stack, Table, Text,
  TextInput, Textarea } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { PageTitle } from "../../components/Layout";
import { del, download, formatDate, get, patch, post, put, type ClassInfo } from "../../lib/api";
import { useMe } from "../../lib/hooks";
import { PersonPicker } from "../../components/PersonPicker";
import { adminGroups, canAdminister } from "../../lib/groups";

export interface StudyDoc {
  id: string; kind: "approval" | "renewal" | "info_sheet"; name: string; size: number; sha256: string; uploaded_at: string;
  url: string; committee?: string; approval_number?: string; pi?: string; institution?: string;
  valid_from?: string | null; valid_until?: string | null;
}
interface MyConsent {
  status: "on" | "paused"; title: string; text: string; approval: StudyDoc | null; info_sheet: StudyDoc | null;
  consented: boolean; chosen: boolean; updated_at: string | null;
}

const fileName = (d: StudyDoc) => d.name.replace(/[^A-Za-z0-9._-]+/g, "_") || "document.pdf";
const openDoc = (d: StudyDoc) => download(d.url.replace(/^\/api/, ""), fileName(d)).catch(notifyError);

/** The approval's particulars in one line: committee, number, validity, PI, institution. */
export function approvalLine(d: StudyDoc) {
  return [d.committee, `approval ${d.approval_number}`, `valid ${d.valid_from} to ${d.valid_until}`, `PI ${d.pi}`, d.institution]
    .filter(Boolean).join(" · ");
}

/** On a student's class page while the study is on: the banner, the documents and the unticked choice. */
export function ConsentCard({ classId }: { classId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["consent", classId], queryFn: () => get<MyConsent>(`/classes/${classId}/consent`) });
  const set = useMutation({ mutationFn: (v: boolean) => put<MyConsent>(`/classes/${classId}/consent`, { consented: v }),
    onSuccess: (r) => { qc.setQueryData(["consent", classId], r); notifyOk(r.consented ? "Thank you: you take part in the study." : "You do not take part in the study."); },
    onError: (e) => notifyError(e) });
  const c = q.data;
  if (!c) return null;
  const paused = c.status === "paused";
  return (
    <Card withBorder data-testid="consent-card">
      <Group gap="xs" mb={4}>
        <Text fw={600} size="sm">Research study: {c.title}</Text>
        {paused && <Badge size="xs" color="orange" variant="light" data-testid="study-paused">paused</Badge>}
      </Group>
      {c.approval && <Text size="xs" c="dimmed" data-testid="study-approval">{approvalLine(c.approval)}</Text>}
      <Group gap="xs" mt={4}>
        {c.info_sheet && <Anchor size="sm" component="button" onClick={() => openDoc(c.info_sheet!)} data-testid="study-info-sheet">
          Participant information sheet (PDF)</Anchor>}
        {c.approval && <Anchor size="sm" component="button" onClick={() => openDoc(c.approval!)} data-testid="study-approval-doc">
          Ethics approval (PDF)</Anchor>}
      </Group>
      <Text size="sm" mt="xs" style={{ whiteSpace: "pre-wrap" }} data-testid="consent-text">{c.text}</Text>
      {paused && <Alert color="orange" p="xs" mt="xs"><Text size="xs">The study is paused until its ethics approval is renewed:
        no new consent now. You can still withdraw.</Text></Alert>}
      <Checkbox mt="sm" checked={c.consented} disabled={set.isPending || (paused && !c.consented)} data-testid="consent-box"
        label="I agree that my work in this class may be used for the study, without my name, e-mail address or roll number"
        onChange={(e) => set.mutate(e.currentTarget.checked)} />
      <Text size="xs" c="dimmed" mt={4}>Taking part or not has no effect on your grades. Your teacher and TAs do not see your
        choice until final grades are given. You can change it at any time
        {c.updated_at ? ` (last changed ${formatDate(c.updated_at, true)})` : ""}.</Text>
    </Card>
  );
}

/** The teacher's and TAs' line: the study is on (or paused) - they never see the choices before release; off: the
 * teacher can ask for it. */
export function StudyStaffLine({ k, refresh }: { k: ClassInfo; refresh: () => void }) {
  const [asking, setAsking] = useState(false);
  const [message, setMessage] = useState("");
  const ask = useMutation({ mutationFn: () => post(`/classes/${k.id}/study-request`, { message }),
    onSuccess: () => { setAsking(false); notifyOk("Asked: an administrator or the study's coordinator will reply."); refresh(); },
    onError: (e) => notifyError(e) });
  if (k.study) {
    return (
      <Alert color="indigo" p="xs" data-testid="study-staff-line">
        <Text size="xs">A research study is {k.study === "paused" ? "paused (its approval is being renewed)" : "on"} in this
          class, run by an independent coordinator. Your students see its information and choose whether to take part; you
          see nothing of their choices until the coordinator releases them after final grades.</Text>
      </Alert>
    );
  }
  if (k.my_role !== "teacher") return null;
  return (
    <Group gap="xs">
      {k.study_requested_at
        ? <Text size="xs" c="dimmed" data-testid="study-requested">Research study requested {formatDate(k.study_requested_at)}.</Text>
        : <Button size="compact-xs" variant="subtle" onClick={() => setAsking(true)} data-testid="study-request">
          Ask for a research study in this class…</Button>}
      {asking && (
        <Modal opened onClose={() => setAsking(false)} title="Ask for a research study" centered>
          <Text size="sm">An administrator or a study coordinator switches it on once the ethics approval, the participant
            information sheet and the approved consent wording are in place. The coordinator must be independent of
            grading: not you and not your TAs.</Text>
          <Textarea mt="sm" label="Message (optional)" value={message} onChange={(e) => setMessage(e.currentTarget.value)}
            data-testid="study-request-message" />
          <Group justify="flex-end" mt="md">
            <Button variant="default" onClick={() => setAsking(false)}>Cancel</Button>
            <Button onClick={() => ask.mutate()} loading={ask.isPending} data-testid="study-request-send">Send</Button>
          </Group>
        </Modal>
      )}
    </Group>
  );
}

// == the Study page ==================================================================================================
export interface StudyPerson { id: number; name: string }
export interface StudyInfo {
  id: string; title: string; text: string; created_at: string; group_id?: string | null; group?: string | null; status: "valid" | "paused" | "expired" | "no approval";
  paused_at: string | null; legacy: boolean; approval: StudyDoc | null;
  documents: (StudyDoc & { withdrawn_at?: string | null; withdrawn_reason?: string })[];
  coordinators: StudyPerson[]; consents: { given: number; withdrawn: number };
  classes: { id: string; title: string; term: string; teacher: string; arm: string; on: boolean; requested_at: string | null;
    coordinators: StudyPerson[] }[];
}
export interface StudyRow { id: string; title: string; term: string; status: string; teacher: string; students: number;
  consented: number; chosen: number; released_at: string | null; closed_at: string | null; study_id: string | null;
  study_title: string | null; arm: string; on: boolean; study_status: "on" | "paused" | "off"; requested_at: string | null;
  study_state: StudyInfo["status"] | null; legacy: boolean; missing: string[]; coordinators: StudyPerson[] }
interface StudyClass extends StudyRow {
  students_list: { user_id: number; name: string; roll_number: string; status: string; consented: boolean; chosen: boolean;
    pseudonym: string | null; updated_at: string | null }[];
}

export const useStudies = () => useQuery({ queryKey: ["studies"], queryFn: () => get<StudyInfo[]>("/study/studies") });

const STATE_COLOUR = { on: "teal", paused: "orange", off: "gray" } as const;
export const STUDY_STATE: Record<StudyInfo["status"], { label: string; color: string }> = {
  valid: { label: "approval valid", color: "teal" }, paused: { label: "paused", color: "orange" },
  expired: { label: "approval expired", color: "red" }, "no approval": { label: "no approval yet", color: "gray" } };

/** /study: the studies, and the coordinator's classes; /study/s/<id>: one study; /study/<class>: one class. */
export function StudyPage() {
  const { id, sid } = useParams();
  const { data: me } = useMe();
  const coordinator = !!me?.is_study_coordinator;
  const list = useQuery({ queryKey: ["study"], queryFn: () => get<StudyRow[]>("/study/classes"), enabled: !id && !sid && coordinator });
  if (me && !coordinator && !canAdminister(me)) return <Text>Study coordinators and administrators only.</Text>;
  if (sid) return <OneStudyPage id={sid} />;
  if (id) return <StudyClassPage id={id} />;
  return (
    <Stack>
      <PageTitle title="Study" />
      <StudiesSection />
      {coordinator && (<>
        <Text fw={600}>Your classes</Text>
        <Text size="sm" c="dimmed">The classes you coordinate (assigned to the class, or to its study). A class runs
          without a study until it is switched on there; its students then choose on their class page. Release the choices
          to the teacher after final grades; export the data of those who agreed.</Text>
        <ErrorBox error={list.error} />
        {list.data && !list.data.length && <Text size="sm" c="dimmed">No classes yet.</Text>}
        {!!list.data?.length && (
          <Table data-testid="study-classes">
            <Table.Thead><Table.Tr><Table.Th>Class</Table.Th><Table.Th>Teacher</Table.Th><Table.Th>Study · arm</Table.Th>
              <Table.Th>Research study</Table.Th><Table.Th>Agreed</Table.Th><Table.Th>Released</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {list.data.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td><Link to={`/study/${r.id}`}>{r.title}</Link>{r.term ? ` · ${r.term}` : ""}</Table.Td>
                  <Table.Td>{r.teacher}</Table.Td>
                  <Table.Td>{r.study_title ? `${r.study_title} · ${r.arm || "no arm"}` : "-"}</Table.Td>
                  <Table.Td><Badge size="sm" variant="light" color={STATE_COLOUR[r.study_status]}>{r.study_status}</Badge>
                    {r.requested_at && r.study_status === "off" && <Text span size="xs" c="dimmed"> requested</Text>}</Table.Td>
                  <Table.Td>{r.consented} of {r.students}</Table.Td>
                  <Table.Td>{r.released_at ? formatDate(r.released_at) : "-"}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </>)}
    </Stack>
  );
}

function OneStudyPage({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["studies", id], queryFn: () => get<StudyInfo>(`/study/studies/${id}`) });
  return (
    <Stack>
      <PageTitle title="Study"><Button variant="default" component={Link} to="/study">All studies</Button></PageTitle>
      <ErrorBox error={q.error} />
      {q.data && <StudyCard st={q.data} />}
    </Stack>
  );
}

function StudiesSection() {
  const qc = useQueryClient();
  const q = useStudies();
  const [title, setTitle] = useState<string | null>(null);
  const create = useMutation({ mutationFn: () => post("/study/studies", { title }),
    onSuccess: () => { setTitle(null); qc.invalidateQueries({ queryKey: ["studies"] }); }, onError: (e) => notifyError(e) });
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text fw={600}>Studies</Text>
        {title === null && <Button size="xs" variant="light" onClick={() => setTitle("")} data-testid="study-new">New study</Button>}
      </Group>
      {title !== null && (
        <Group align="flex-end">
          <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} w={360} data-testid="study-new-title" />
          <Button size="xs" disabled={!title.trim()} loading={create.isPending} onClick={() => create.mutate()}
            data-testid="study-new-save">Create</Button>
          <Button size="xs" variant="default" onClick={() => setTitle(null)}>Cancel</Button>
        </Group>
      )}
      <ErrorBox error={q.error} />
      {q.data && !q.data.length && <Text size="sm" c="dimmed">No studies yet.</Text>}
      {q.data?.map((st) => <StudyCard key={st.id} st={st} />)}
    </Stack>
  );
}

/** A file as base64 (the documents route takes JSON, like the other uploads of settings). */
export function toBase64(f: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).replace(/^data:[^,]*,/, ""));
    r.onerror = () => reject(r.error);
    r.readAsDataURL(f);
  });
}

const KIND_LABEL = { approval: "Ethics approval", renewal: "Renewal", info_sheet: "Information sheet" } as const;

/** One study for its managers: state, approval, coordinators, classes, consents, documents (withdraw / replace),
 * the wording, pause, export. */
export function StudyCard({ st }: { st: StudyInfo }) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  // a site admin, or a group admin of the study's group (G5): choose its coordinators; a group admin who does not
  // coordinate it sees it and pauses it, without the wording, the documents or the export
  const admin = me?.role === "admin" || adminGroups(me).some((g) => g.id === st.group_id);
  const viewOnly = me?.role !== "admin" && admin && !me?.is_study_coordinator;
  const [text, setText] = useState<string | null>(null);
  const [doc, setDoc] = useState<{ replaces?: StudyInfo["documents"][number] } | null>(null);
  const [withdrawing, setWithdrawing] = useState<StudyInfo["documents"][number] | null>(null);
  const [reason, setReason] = useState("");
  const [who, setWho] = useState("");
  const [removing, setRemoving] = useState<StudyPerson | null>(null);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["studies"] }); qc.invalidateQueries({ queryKey: ["study"] }); };
  const wording = useMutation({ mutationFn: () => patch(`/study/studies/${st.id}`, { text: text ?? "" }),
    onSuccess: () => { notifyOk("Wording saved."); setText(null); refresh(); }, onError: (e) => notifyError(e) });
  const pause = useMutation({ mutationFn: (paused: boolean) => post(`/study/studies/${st.id}/pause`, { paused }),
    onSuccess: () => refresh(), onError: (e) => notifyError(e) });
  const addCoord = useMutation({ mutationFn: () => post(`/study/studies/${st.id}/coordinators`, { who }),
    onSuccess: () => { setWho(""); notifyOk("Coordinator added."); refresh(); }, onError: (e) => notifyError(e) });
  const removeCoord = useMutation({ mutationFn: (uid: number) => del(`/study/studies/${st.id}/coordinators/${uid}`),
    onSuccess: () => { setRemoving(null); refresh(); }, onError: (e) => notifyError(e) });
  const withdraw = useMutation({ mutationFn: () => post(`/study/studies/${st.id}/documents/${withdrawing!.id}/withdraw`, { reason }),
    onSuccess: () => { setWithdrawing(null); setReason(""); refresh(); }, onError: (e) => notifyError(e) });
  const arms = [...new Set(st.classes.map((c) => c.arm).filter(Boolean))];
  const state = STUDY_STATE[st.status];
  return (
    <Card withBorder data-testid={`study-${st.id}`}>
      <Group justify="space-between" mb={4}>
        <Group gap="xs"><Anchor component={Link} to={`/study/s/${st.id}`} fw={600}>{st.title}</Anchor>
          <Badge size="sm" variant="light" color={state.color} data-testid="study-status">{state.label}</Badge></Group>
        <Group gap="xs">
          <Button size="compact-xs" variant="default" data-testid="study-pause" onClick={() => pause.mutate(st.status !== "paused")}>
            {st.status === "paused" ? "Resume" : "Pause"}</Button>
          {!viewOnly && <Button size="compact-xs" variant="default" data-testid="study-export-all" disabled={st.status !== "valid"}
            onClick={() => download(`/study/studies/${st.id}/export.zip`, "study_export.zip").catch(notifyError)}>
            Export{me?.role === "admin" ? "" : " (your classes)"}</Button>}
          {!viewOnly && arms.map((a) => <Button key={a} size="compact-xs" variant="default" data-testid={`study-export-arm-${a}`}
            disabled={st.status !== "valid"}
            onClick={() => download(`/study/studies/${st.id}/export.zip?arm=${encodeURIComponent(a)}`, `study_export_${a}.zip`).catch(notifyError)}>
            Export arm {a}</Button>)}
        </Group>
      </Group>
      {st.legacy && <Alert color="gray" p="xs" mb="xs" data-testid="study-legacy"><Text size="xs">Made by the upgrade from the
        per-class consent its class collected before studies existed (its wording is that class's). The class stays with
        it: complete it (approval, information sheet, coordinator) and switch it on there, or leave it off and run a new
        study in a new class.</Text></Alert>}
      {st.approval && <Text size="xs" c="dimmed" data-testid="study-approval-line">{approvalLine(st.approval)}</Text>}
      <Text size="xs" c="dimmed" data-testid="study-consents">Consents: {st.consents.given} given, {st.consents.withdrawn} withdrawn</Text>

      <Text fw={600} size="sm" mt="sm">Coordinators</Text>
      <Group gap={4} data-testid="study-coordinators">
        {st.coordinators.map((c) => <Badge key={c.id} variant="light" rightSection={admin ? (
          <Anchor size="xs" component="button" onClick={() => setRemoving(c)} aria-label={`Remove ${c.name}`}
            data-testid={`coordinator-remove-${c.id}`}>×</Anchor>) : null}>{c.name}</Badge>)}
        {!st.coordinators.length && <Text size="xs" c="dimmed">none for the whole study</Text>}
      </Group>
      {admin && <Group gap="xs" mt={4} align="flex-end">
        <PersonPicker key={st.coordinators.length} url={`/study/studies/${st.id}/coordinator-candidates`} label="Add a coordinator"
          onPick={setWho} testId="study-coordinator-who" />
        <Button size="xs" variant="light" disabled={!who.trim()} loading={addCoord.isPending} onClick={() => addCoord.mutate()}
          data-testid="study-coordinator-add">Add</Button>
        <Text size="xs" c="dimmed" maw={360}>They coordinate every class of the study and get the Study coordinator permission;
          never a teacher or TA of one of its classes.</Text>
      </Group>}

      <Text fw={600} size="sm" mt="sm">Classes</Text>
      <Table fz="xs" data-testid="study-class-list">
        <Table.Tbody>
          {st.classes.map((c) => (
            <Table.Tr key={c.id}>
              <Table.Td>{c.title}{c.term ? ` · ${c.term}` : ""}</Table.Td><Table.Td>{c.teacher}</Table.Td>
              <Table.Td>{c.arm || "no arm"}</Table.Td>
              <Table.Td><Badge size="xs" variant="light" color={c.on ? "teal" : "gray"}>{c.on ? "on" : "off"}</Badge>
                {c.requested_at && !c.on && <Badge size="xs" ml={4} color="indigo" variant="light">requested</Badge>}</Table.Td>
              <Table.Td>{c.coordinators.map((p) => p.name).join(", ")}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {!st.classes.length && <Text size="xs" c="dimmed">No classes yet: choose this study in a class (Admin → Classes →
        Research study, or the class under Study).</Text>}

      <Text fw={600} size="sm" mt="sm">Documents</Text>
      <Table fz="xs" data-testid="study-documents">
        <Table.Tbody>
          {st.documents.map((d) => (
            <Table.Tr key={d.id} c={d.withdrawn_at ? "dimmed" : undefined} data-testid={`study-doc-${d.id}`}>
              <Table.Td>{KIND_LABEL[d.kind]}</Table.Td>
              <Table.Td><Anchor size="xs" component="button" onClick={() => openDoc(d)}>{d.name}</Anchor></Table.Td>
              <Table.Td>{d.kind !== "info_sheet" ? `${d.approval_number} · ${d.valid_from} to ${d.valid_until}` : ""}</Table.Td>
              <Table.Td>{formatDate(d.uploaded_at)}</Table.Td>
              <Table.Td>{viewOnly ? null : d.withdrawn_at
                ? <Text span size="xs" c="dimmed">withdrawn {formatDate(d.withdrawn_at)}: {d.withdrawn_reason}</Text>
                : <Group gap={4} wrap="nowrap">
                  <Button size="compact-xs" variant="subtle" onClick={() => setDoc({ replaces: d })} data-testid={`doc-replace-${d.id}`}>Replace…</Button>
                  <Button size="compact-xs" variant="subtle" color="red" onClick={() => setWithdrawing(d)} data-testid={`doc-withdraw-${d.id}`}>Withdraw…</Button>
                </Group>}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {!st.documents.length && <Text size="xs" c="dimmed">No documents yet: the ethics approval and the participant information
        sheet (PDF) are needed before the study can be switched on in a class.</Text>}
      {!viewOnly && <Group mt="xs"><Button size="compact-xs" variant="light" onClick={() => setDoc({})} data-testid="study-add-document">
        Add a document…</Button></Group>}

      {viewOnly ? <Text size="xs" c="dimmed" mt="sm" data-testid="study-view-only">As a group admin you see this study, pause it
        and choose its coordinators; its coordinators or a site admin change its wording and documents and export it.</Text> : <>
      <Textarea mt="sm" autosize minRows={3} label="Approved consent wording" value={text ?? st.text}
        onChange={(e) => setText(e.currentTarget.value)} data-testid="study-wording"
        description="Word for word as the ethics committee approved it. Students see it with the choice." />
      <Group justify="flex-end" mt="xs"><Button size="xs" disabled={text === null} loading={wording.isPending}
        onClick={() => wording.mutate()} data-testid="study-wording-save">Save wording</Button></Group></>}
      {doc && <DocumentModal st={st} replaces={doc.replaces} close={() => setDoc(null)} done={refresh} />}
      {removing && (
        <Modal opened onClose={() => setRemoving(null)} title={`Remove ${removing.name} as a coordinator?`} centered>
          <Text size="sm">{removing.name} no longer coordinates the classes of “{st.title}” (unless assigned to one of them
            directly) and is told. Their Study coordinator permission stays (Admin → the user's page).</Text>
          <Group justify="flex-end" mt="md">
            <Button variant="default" onClick={() => setRemoving(null)}>Cancel</Button>
            <Button color="red" loading={removeCoord.isPending} onClick={() => removeCoord.mutate(removing.id)}
              data-testid="coordinator-remove-confirm">Remove</Button>
          </Group>
        </Modal>
      )}
      {withdrawing && (
        <Modal opened onClose={() => setWithdrawing(null)} title={`Withdraw “${withdrawing.name}”`} centered>
          <Text size="sm">It stays in the study's record (marked withdrawn, for administrators and coordinators); students no
            longer see it. Withdrawing the approval in force pauses the study's classes until a valid one is added.</Text>
          <TextInput mt="sm" label="Why" value={reason} onChange={(e) => setReason(e.currentTarget.value)} data-testid="doc-withdraw-reason" />
          <Group justify="flex-end" mt="md">
            <Button variant="default" onClick={() => setWithdrawing(null)}>Cancel</Button>
            <Button color="red" disabled={!reason.trim()} loading={withdraw.isPending} onClick={() => withdraw.mutate()}
              data-testid="doc-withdraw-confirm">Withdraw</Button>
          </Group>
        </Modal>
      )}
    </Card>
  );
}

export function DocumentModal({ st, replaces, close, done }: { st: StudyInfo; replaces?: StudyDoc; close: () => void; done: () => void }) {
  const current = st.documents.filter((d) => !d.withdrawn_at);
  const [kind, setKind] = useState<string>(replaces?.kind ?? (current.some((d) => d.kind === "approval") ? "renewal" : "approval"));
  const [file, setFile] = useState<File | null>(null);
  const base = replaces && replaces.kind !== "info_sheet" ? replaces : undefined;
  const [f, setF] = useState({ committee: base?.committee ?? "", approval_number: base?.approval_number ?? "",
    valid_from: base?.valid_from ?? "", valid_until: base?.valid_until ?? "", pi: base?.pi ?? "", institution: base?.institution ?? "" });
  const last = [...current].reverse().find((d) => d.kind !== "info_sheet");
  const save = useMutation({
    mutationFn: async () => post(`/study/studies/${st.id}/documents`, {
      kind, name: file!.name, content_b64: await toBase64(file!), ...(kind === "info_sheet" ? {} : f),
      ...(replaces ? { replaces: replaces.id } : {}) }),
    onSuccess: () => { notifyOk(replaces ? "Replaced: the old document is kept, withdrawn." : "Document kept."); done(); close(); },
    onError: (e) => notifyError(e) });
  const approval = kind !== "info_sheet";
  const ready = !!file && (!approval || Object.values(f).every((v) => v.trim()));
  const field = (k: keyof typeof f, label: string, type = "text") => (
    <TextInput size="xs" label={label} type={type} value={f[k]} data-testid={`doc-${k}`}
      onChange={(e) => { const v = e.currentTarget.value; setF((x) => ({ ...x, [k]: v })); }} />);
  return (
    <Modal opened onClose={close} title={replaces ? `Replace “${replaces.name}”` : `A document of “${st.title}”`} centered size="lg">
      <Stack gap="xs">
        <Select size="xs" label="Document" value={kind} onChange={(v) => v && setKind(v)} allowDeselect={false} data-testid="doc-kind"
          disabled={!!replaces}
          data={[{ value: "approval", label: "Ethics approval" }, { value: "renewal", label: "Renewal of the approval" },
            { value: "info_sheet", label: "Participant information sheet" }]} />
        <FileInput size="xs" label="PDF" accept="application/pdf" value={file} onChange={setFile} data-testid="doc-file" />
        {approval && (<>
          {last && !replaces && <Button size="compact-xs" variant="subtle" onClick={() => setF({ committee: last.committee ?? "",
            approval_number: last.approval_number ?? "", valid_from: "", valid_until: "", pi: last.pi ?? "",
            institution: last.institution ?? "" })}>Copy the particulars of the last approval</Button>}
          <SimpleGrid cols={2} spacing="xs">
            {field("committee", "Ethics committee")}{field("approval_number", "Approval number")}
            {field("valid_from", "Valid from", "date")}{field("valid_until", "Valid until", "date")}
            {field("pi", "Principal investigator")}{field("institution", "Institution")}
          </SimpleGrid>
        </>)}
        <Text size="xs" c="dimmed">Documents are kept with the class records. A replaced or withdrawn document stays in the
          record, marked, and is no longer shown to students. After “valid until” the study pauses in its classes until a
          renewal is added.</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>Cancel</Button>
          <Button disabled={!ready} loading={save.isPending} onClick={() => save.mutate()} data-testid="doc-save">
            {replaces ? "Replace" : "Keep"}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** The class's study, arm and switch (the class's coordinator, or an admin from Admin -> Classes): loads the class's
 * settings itself and says what is missing before it can be switched on. */
export function ClassStudyForm({ classId, onSaved }: { classId: string; onSaved?: (row: StudyRow) => void }) {
  const qc = useQueryClient();
  const studies = useStudies();
  const q = useQuery({ queryKey: ["study", classId, "settings"], queryFn: () => get<StudyRow>(`/study/classes/${classId}/settings`) });
  const [sid, setSid] = useState<string | null | undefined>(undefined);
  const [a, setA] = useState<string | undefined>(undefined);
  const [tried, setTried] = useState(false);
  const save = useMutation({ mutationFn: (body: Record<string, unknown>) => patch<StudyRow>(`/study/classes/${classId}`, body),
    onSuccess: (r) => { notifyOk(r.on ? "The research study is on in this class." : "Saved."); setSid(undefined); setA(undefined);
      setTried(false); qc.setQueryData(["study", classId, "settings"], r); qc.invalidateQueries({ queryKey: ["study"] });
      qc.invalidateQueries({ queryKey: ["studies"] }); onSaved?.(r); },
    onError: (e) => notifyError(e) });
  const r = q.data;
  if (q.error) return <ErrorBox error={q.error} />;
  if (!r) return null;
  const study = sid === undefined ? r.study_id : sid;
  const arm = a ?? r.arm;
  const changed = study !== r.study_id || arm.trim() !== r.arm;
  const missing = r.missing;
  return (
    <Card withBorder data-testid="class-study-form">
      <Group gap="xs" mb={4}><Text fw={600} size="sm">Research study in this class</Text>
        <Badge size="sm" variant="light" color={r.on ? (r.study_status === "paused" ? "orange" : "teal") : "gray"}
          data-testid="class-study-state">{r.on ? r.study_status : "off"}</Badge>
        {r.coordinators.length > 0 && <Text size="xs" c="dimmed">coordinators: {r.coordinators.map((c) => c.name).join(", ")}</Text>}</Group>
      <Group align="flex-end" gap="xs">
        <Select size="xs" w={280} label="Study" placeholder="none" value={study} onChange={setSid} clearable data-testid="class-study-select"
          data={(studies.data ?? []).map((s) => ({ value: s.id, label: s.title }))} disabled={r.on} />
        <TextInput size="xs" w={160} label="Arm" placeholder="PRAYOGA / comparison" value={arm}
          onChange={(e) => setA(e.currentTarget.value)} data-testid="class-study-arm" />
        <Button size="xs" variant="default" disabled={!changed} loading={save.isPending}
          onClick={() => save.mutate({ study_id: study, arm })} data-testid="class-study-save">Save</Button>
        {r.on
          ? <Button size="xs" color="gray" variant="light" onClick={() => save.mutate({ on: false })} data-testid="class-study-off">Switch off</Button>
          : <Button size="xs" loading={save.isPending} data-testid="class-study-on"
            onClick={() => (changed ? notifyError(new Error("Save the study and the arm first.")) : missing.length ? setTried(true) : save.mutate({ on: true }))}>
            Switch on</Button>}
      </Group>
      {!r.on && missing.length > 0 && (
        <Alert color={tried ? "red" : "orange"} p="xs" mt="xs" data-testid="class-study-missing">
          <Text size="xs" fw={600}>Before the study can be switched on here:</Text>
          <List size="xs">{missing.map((m) => <List.Item key={m}>{m}</List.Item>)}</List>
        </Alert>
      )}
      {r.legacy && <Text size="xs" c="dimmed" mt={4}>This class's study was made by the upgrade from its earlier per-class
        consent; the class stays with it (see the study under Study).</Text>}
      <Text size="xs" c="dimmed" mt={4}>Off: the class runs normally and its students see nothing about a study. Switching off
        keeps the choices already made as records.</Text>
    </Card>
  );
}

function StudyClassPage({ id }: { id: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["study", id], queryFn: () => get<StudyClass>(`/study/classes/${id}`) });
  const [releasing, setReleasing] = useState(false);
  const refresh = () => { qc.invalidateQueries({ queryKey: ["study"] }); qc.invalidateQueries({ queryKey: ["studies"] }); };
  const release = useMutation({ mutationFn: () => post(`/study/classes/${id}/release`),
    onSuccess: () => { setReleasing(false); refresh(); }, onError: (e) => notifyError(e) });
  if (q.error) return <ErrorBox error={q.error} />;
  const k = q.data;
  if (!k) return null;
  return (
    <Stack>
      <PageTitle title={`Study: ${k.title}`}>
        <Button variant="default" component={Link} to="/study">All classes</Button>
        <Button variant="default" onClick={() => download(`/study/classes/${id}/export.zip`, "study_export.zip").catch(notifyError)}
          data-testid="study-export">Export (pseudonymised)</Button>
        <Button variant="default" onClick={() => download(`/study/classes/${id}/key.csv`, "study_key.csv").catch(notifyError)}
          data-testid="study-key">Key (CSV)</Button>
      </PageTitle>
      <Group gap="xs">
        <Text size="sm" c="dimmed">{[k.term, `teacher ${k.teacher}`, k.status].filter(Boolean).join(" · ")}</Text>
        <Badge variant="light">{k.consented} of {k.students} agreed</Badge>
        {k.released_at ? <Badge color="teal" variant="light">released {formatDate(k.released_at)}</Badge>
          : <Button size="xs" color="orange" variant="light" onClick={() => setReleasing(true)} data-testid="study-release">
            Release to the teacher…</Button>}
        {k.requested_at && !k.on && <Badge color="indigo" variant="light">requested by the teacher {formatDate(k.requested_at)}</Badge>}
      </Group>
      <ClassStudyForm classId={k.id} onSaved={() => refresh()} />
      {k.study_status === "paused" && <Alert color="orange" p="xs"><Text size="sm">Paused: no ethics approval is valid today. No new
        consent and no export until a renewal is added under Study.</Text></Alert>}
      <Table striped fz="sm" data-testid="study-students">
        <Table.Thead><Table.Tr><Table.Th>Roll</Table.Th><Table.Th>Student</Table.Th><Table.Th>Choice</Table.Th>
          <Table.Th>Pseudonym</Table.Th><Table.Th>Changed</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {k.students_list.map((s) => (
            <Table.Tr key={s.user_id}>
              <Table.Td>{s.roll_number || "-"}</Table.Td>
              <Table.Td>{s.name}{s.status === "removed" && <Badge ml={4} size="xs" color="gray" variant="light">removed</Badge>}</Table.Td>
              <Table.Td>{s.consented ? <Badge color="teal" variant="light">agreed</Badge> : s.chosen ? "withdrawn / no" : "not chosen"}</Table.Td>
              <Table.Td ff="monospace">{s.pseudonym ?? "-"}</Table.Td>
              <Table.Td>{formatDate(s.updated_at, true)}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <Text size="xs" c="dimmed">The export holds the agreeing students' submissions (answers, frozen outputs, runs, times)
        under their pseudonyms, with the study and the arm, without names, e-mail addresses or roll numbers. Keep the key
        apart from it. Downloads are recorded.</Text>
      {releasing && (
        <Modal opened onClose={() => setReleasing(false)} title="Release the choices to the teacher" centered>
          <Alert color="orange" p="xs"><Text size="sm">After final grades only: the teacher and the TAs will see who agreed to
            take part. This cannot be taken back.</Text></Alert>
          <Group justify="flex-end" mt="md">
            <Button variant="default" onClick={() => setReleasing(false)}>Cancel</Button>
            <Button color="orange" onClick={() => release.mutate()} loading={release.isPending} data-testid="study-release-confirm">Release</Button>
          </Group>
        </Modal>
      )}
    </Stack>
  );
}
