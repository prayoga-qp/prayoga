// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A class (/classes/<id>): its assignments; for the teacher and the TAs also the people (join requests, TAs,
// students - removed ones too), the grants of illustrative projects, the downloads, and the class's settings.
// What a button does is the server's rule (classes.py); the page shows only what the user's role allows ("can").
import { Alert, Anchor, Badge, Button, Card, Code, Group, Modal, Select, Stack, Table, Tabs, Text, TextInput, Textarea, ActionIcon } from "@mantine/core";
import { NumberField, useNumbersValid } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { PageTitle } from "../../components/Layout";
import { del, download, formatDate, get, patch, post, request, type ClassInfo, type ClassMemberInfo, type Grant,
  type Project } from "../../lib/api";
import { useMe } from "../../lib/hooks";
import { ROLE_LABEL, StatusBadge } from "./Classes";
import { DueDate, DueInput, personLabel } from "./due";
import { ExportPackageModal, PackageLine, UsePackageModal } from "./Packages";
import { ConsentCard, StudyStaffLine } from "./Study";
import { PersonPicker } from "../../components/PersonPicker";

export function ClassPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "assignments";
  const q = useQuery({ queryKey: ["class", id], queryFn: () => get<ClassInfo>(`/classes/${id}`) });
  const qc = useQueryClient();
  const refresh = () => { qc.invalidateQueries({ queryKey: ["class", id] }); qc.invalidateQueries({ queryKey: ["classes"] }); };
  const setStatus = useMutation({
    mutationFn: (status: string) => patch(`/classes/${id}`, { status }),
    onSuccess: refresh, onError: (e) => notifyError(e),
  });
  const newCode = useMutation({ mutationFn: () => post(`/classes/${id}/join-code`), onSuccess: refresh });
  if (q.error) return <ErrorBox error={q.error} />;
  const k = q.data;
  if (!k) return null;
  const staff = k.can.view_roster;
  return (
    <Stack>
      <PageTitle title={k.title}>
        <Button variant="default" component={Link} to="/classes">All classes</Button>
        {k.can.edit && k.status === "draft" && <Button onClick={() => setStatus.mutate("open")} data-testid="class-open">Open the class</Button>}
        {k.can.edit && k.status === "open" && <Button color="dark" variant="light" onClick={() => setStatus.mutate("closed")}
          data-testid="class-close">Close the class</Button>}
        {k.can.edit && k.status === "closed" && <Button variant="light" onClick={() => setStatus.mutate("open")}>Open again</Button>}
      </PageTitle>
      <Group gap="xs">
        <StatusBadge status={k.status} />
        <Text size="sm" c="dimmed">{[k.term, `teacher ${k.teacher}`].filter(Boolean).join(" · ")}</Text>
        <Badge variant="outline" size="sm">{k.my_role ? ROLE_LABEL[k.my_role] : "Admin view"}</Badge>
        {k.advanced && <Badge variant="light" color="violet" size="sm" data-testid="class-advanced"
          title="Students' assignment copies run with the Advanced plan's resources per job (set by an administrator)">
          Advanced resources</Badge>}
        {staff && <Text size="sm" c="dimmed">{k.students} students{k.requests ? ` · ${k.requests} waiting` : ""}
          {k.removed ? ` · ${k.removed} removed` : ""}</Text>}
      </Group>
      {k.join_code && (
        <Card withBorder p="xs" data-testid="join-code-card">
          <Group gap="sm">
            <Text size="sm">Join code</Text>
            <Code fz="lg" data-testid="join-code-value">{k.join_code.slice(0, 4)}-{k.join_code.slice(4)}</Code>
            <Button size="compact-xs" variant="subtle" onClick={() => newCode.mutate()} loading={newCode.isPending}>New code</Button>
            <Text size="xs" c="dimmed">{k.status === "open" ? "Students ask to join with it; you or a TA approve."
              : "Students can join once the class is open."}</Text>
          </Group>
        </Card>
      )}
      {k.my_role === "student" && k.my_status === "active" && k.study && <ConsentCard classId={k.id} />}
      {(k.my_role === "teacher" || k.my_role === "ta") && <StudyStaffLine k={k} refresh={refresh} />}
      {k.my_role === "student" && k.status !== "closed" && (
        <Alert color="gray" p="xs"><Text size="xs">While this class is open, the illustrative projects and your copies of
          them are hidden; they come back when it closes.</Text></Alert>
      )}
      <Tabs value={tab} onChange={(t) => setParams(t && t !== "assignments" ? { tab: t } : {}, { replace: true })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="assignments">Assignments</Tabs.Tab>
          {staff && <Tabs.Tab value="people">People {k.requests ? <Badge size="xs" color="orange" ml={4}>{k.requests}</Badge> : null}</Tabs.Tab>}
          {staff && <Tabs.Tab value="grants">Illustrative projects</Tabs.Tab>}
          {(staff || k.can.delete) && <Tabs.Tab value="settings">Downloads & settings</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="assignments" pt="md"><AssignmentsTab k={k} /></Tabs.Panel>
        {staff && <Tabs.Panel value="people" pt="md"><PeopleTab k={k} refresh={refresh} /></Tabs.Panel>}
        {staff && <Tabs.Panel value="grants" pt="md"><GrantsTab k={k} refresh={refresh} /></Tabs.Panel>}
        <Tabs.Panel value="settings" pt="md"><SettingsTab k={k} refresh={refresh} /></Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

// -- assignments -----------------------------------------------------------------------------------------------------
function AssignmentsTab({ k }: { k: ClassInfo }) {
  const [creating, setCreating] = useState(false);
  const [fromPackage, setFromPackage] = useState(false);
  const [exporting, setExporting] = useState(false);
  const list = k.assignments ?? [];
  return (
    <Stack>
      {k.can.manage_assignments && (
        <Group><Button size="xs" onClick={() => setCreating(true)} data-testid="new-assignment">New assignment</Button>
          <Button size="xs" variant="default" onClick={() => setFromPackage(true)} data-testid="from-package">From a course package…</Button>
          {!!list.length && <Button size="xs" variant="default" onClick={() => setExporting(true)} data-testid="export-package">
            Export as course package…</Button>}</Group>
      )}
      {!list.length && <Text size="sm" c="dimmed">No assignments yet.</Text>}
      {list.map((a) => (
        <Card withBorder key={a.id} data-testid="assignment-card">
          <Group justify="space-between">
            <Anchor component={Link} to={`/assignments/${a.id}`} fw={600}>{a.title}</Anchor>
            <StatusBadge status={a.status} />
          </Group>
          {a.my_submissions !== undefined ? (<>
            {a.my_submissions.length
              ? <Text size="sm" fw={600} data-testid="assignment-due">{a.due_at ? `Due ${formatDate(a.due_at, true)}` : "No due date"}</Text>
              : <DueDate iso={a.due_at} testId="assignment-due" />}
            <Text size="sm" c="dimmed" data-testid="assignment-mine">{a.my_copy ? "Started" : "Not started"}
              {a.my_submissions.length ? <> · submitted {formatDate(a.my_submissions[0].submitted_at, true)}
                {a.my_submissions[0].late && <Text span c="red" size="sm"> (late)</Text>}</> : ""}</Text>
          </>) : (<>
            <Text size="sm" fw={600} data-testid="assignment-due">{a.due_at ? `Due ${formatDate(a.due_at, true)}` : "No due date"}</Text>
            <Text size="sm" c="dimmed" data-testid="assignment-count">{a.submitted ?? 0} of {a.students_total ?? k.students} submitted
              · {a.copies ?? 0} started{a.template ? ` · template ${a.template.name}` : " · template gone"}</Text>
            {a.package && <PackageLine p={a.package} />}
          </>)}
        </Card>
      ))}
      {creating && <NewAssignmentModal classId={k.id} onClose={() => setCreating(false)} />}
      {fromPackage && <UsePackageModal classId={k.id} onClose={() => setFromPackage(false)} />}
      {exporting && <ExportPackageModal k={k} onClose={() => setExporting(false)} />}
    </Stack>
  );
}

function NewAssignmentModal({ classId, onClose }: { classId: string; onClose: () => void }) {
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => get<Project[]>("/projects") });
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [template, setTemplate] = useState<string | null>(null);
  const [due, setDue] = useState("");
  const [dueOk, setDueOk] = useState(true);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: () => post<{ id: string }>(`/classes/${classId}/assignments`, {
      title, description, template_project_id: template, due_at: due ? new Date(due).toISOString() : null }),
    onSuccess: (a) => { qc.invalidateQueries({ queryKey: ["class", classId] }); onClose(); navigate(`/assignments/${a.id}`); },
  });
  const mine = (projects.data ?? []).filter((p) => (p.my_role ?? "owner") === "owner" && !p.assignment_id && !p.frozen_at);
  return (
    <Modal opened onClose={onClose} title="New assignment" centered size="lg">
      <Stack>
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-testid="assignment-title" />
        <Select label="Template: one of your projects" description="Each student starts from a copy of its files and set-up, without its results"
          searchable value={template} onChange={setTemplate} data-testid="assignment-template"
          data={mine.map((p) => ({ value: p.id, label: `${p.name} (${p.product})` }))} />
        <Textarea label="What to do" value={description} onChange={(e) => setDescription(e.currentTarget.value)} autosize minRows={3} />
        <DueInput label="Due (optional)" value={due} onChange={setDue} onValid={setDueOk}
          description="Later submissions are marked late, not refused" />
        <ErrorBox error={create.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => create.mutate()} loading={create.isPending} disabled={!title.trim() || !template || !dueOk}
            data-testid="assignment-create">Create (as a draft)</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// -- people ----------------------------------------------------------------------------------------------------------
function PeopleTab({ k, refresh }: { k: ClassInfo; refresh: () => void }) {
  const members = k.members ?? [];
  const [ta, setTa] = useState("");
  const [deleting, setDeleting] = useState<ClassMemberInfo | null>(null);
  const [granting, setGranting] = useState<number | null>(null);
  const canGrant = k.can.grant && k.status !== "closed";
  const grantButton = (m: ClassMemberInfo) => canGrant && m.status === "active" && m.role !== "teacher" && (
    <Button size="compact-xs" variant="subtle" onClick={() => setGranting(m.user_id)}
      data-testid={`grant-${m.user_id}`}>Grant example…</Button>);
  const act = useMutation({
    mutationFn: ({ method, path, body }: { method: string; path: string; body?: unknown }) => request(method, path, body),
    onSuccess: () => { refresh(); setTa(""); }, onError: (e) => notifyError(e),
  });
  const requests = members.filter((m) => m.status === "requested");
  const staff = members.filter((m) => m.role !== "student");
  const students = members.filter((m) => m.role === "student" && m.status !== "requested");
  return (
    <Stack>
      {!!requests.length && (
        <Card withBorder data-testid="join-requests">
          <Text fw={600} size="sm" mb="xs">Asking to join</Text>
          <Table fz="sm">
            <Table.Tbody>
              {requests.map((m) => (
                <Table.Tr key={m.user_id}>
                  <Table.Td><Person name={m.name} email={m.email} /></Table.Td>
                  <Table.Td><Text size="xs">{m.roll_number || "-"}</Text></Table.Td>
                  <Table.Td><Text size="xs" c="dimmed">{m.message}</Text></Table.Td>
                  <Table.Td>{formatDate(m.requested_at, true)}</Table.Td>
                  <Table.Td><Group gap={4} justify="flex-end">
                    <Button size="compact-xs" color="teal" data-testid={`approve-${m.user_id}`}
                      onClick={() => act.mutate({ method: "POST", path: `/classes/${k.id}/requests/${m.user_id}/approve` })}>Approve</Button>
                    <Button size="compact-xs" variant="light" color="red" data-testid={`decline-${m.user_id}`}
                      onClick={() => act.mutate({ method: "POST", path: `/classes/${k.id}/requests/${m.user_id}/decline` })}>Decline</Button>
                  </Group></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Card>
      )}
      <Card withBorder>
        <Text fw={600} size="sm" mb="xs">Teacher and TAs</Text>
        {staff.map((m) => (
          <Group key={m.user_id} justify="space-between">
            <Text size="sm" component="div">{m.name} <Text span c="dimmed" size="xs">{ROLE_LABEL[m.role]}{personLabel(m.name, m.email).sub ? ` · ${m.email}` : ""}</Text>
              {m.outside_group && <Badge size="xs" variant="light" color="grape" ml={6} component="span" data-testid={`outside-${m.user_id}`}
                title="A TA from another group: this class only, no rights in its group">outside the group</Badge>}</Text>
            <Group gap={4}>{grantButton(m)}
            {(k.can.manage_tas || k.group_admin) && m.role === "ta" && (
              <Button size="compact-xs" variant="subtle" color="red"
                onClick={() => act.mutate({ method: "DELETE", path: `/classes/${k.id}/members/${m.user_id}` })}>Remove</Button>)}
            </Group>
          </Group>
        ))}
        {k.can.manage_tas && (
          <Group mt="xs" align="flex-end">
            <PersonPicker key={k.members?.length} url={`/classes/${k.id}/ta-candidates`} label="Add a TA" onPick={setTa} testId="ta-who" />
            <Button size="xs" disabled={!ta.trim()} onClick={() => act.mutate({ method: "POST", path: `/classes/${k.id}/tas`, body: { who: ta } })}
              data-testid="ta-add">Add</Button>
          </Group>
        )}
      </Card>
      <Card withBorder>
        <Text fw={600} size="sm" mb="xs">Students</Text>
        {!students.length && <Text size="sm" c="dimmed">No students yet.</Text>}
        <Table fz="sm" data-testid="students-table">
          <Table.Tbody>
            {students.map((m) => (
              <Table.Tr key={m.user_id}>
                <Table.Td><Person name={m.name} email={m.email} /></Table.Td>
                <Table.Td><RollNumber k={k} m={m} onSaved={refresh} /></Table.Td>
                {k.consent_released && <Table.Td data-testid={`consent-${m.user_id}`}>{m.consented
                  ? <Badge size="xs" color="teal" variant="light">in the study</Badge> : <Text size="xs" c="dimmed">not in the study</Text>}</Table.Td>}
                <Table.Td>{m.status === "removed"
                  ? <Badge color="gray" variant="light">student removed {formatDate(m.removed_at)}</Badge>
                  : <Text size="xs" c="dimmed">joined {formatDate(m.decided_at)}</Text>}</Table.Td>
                <Table.Td>{m.submissions ?? 0} submission{m.submissions === 1 ? "" : "s"}</Table.Td>
                <Table.Td><Group gap={4} justify="flex-end">
                  {grantButton(m)}
                  {k.can.remove_student && m.status === "active" && (
                    <Button size="compact-xs" variant="subtle" color="red" data-testid={`remove-${m.user_id}`}
                      onClick={() => act.mutate({ method: "DELETE", path: `/classes/${k.id}/members/${m.user_id}` })}>Remove</Button>)}
                  {k.can.delete_submissions && !!m.submissions && (
                    <Button size="compact-xs" variant="light" color="red" data-testid={`delete-subs-${m.user_id}`}
                      onClick={() => setDeleting(m)}>Delete submissions</Button>)}
                </Group></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        <Text size="xs" c="dimmed" mt="xs">A removed student keeps their copies as ordinary projects; their submissions stay
          with the class.</Text>
      </Card>
      {deleting && <DeleteSubmissionsModal k={k} m={deleting} onClose={() => { setDeleting(null); refresh(); }} />}
      {granting !== null && <GrantModal k={k} preset={granting} onClose={() => { setGranting(null); refresh(); }} />}
    </Stack>
  );
}

function DeleteSubmissionsModal({ k, m, onClose }: { k: ClassInfo; m: ClassMemberInfo; onClose: () => void }) {
  const n = m.submissions ?? 0;
  const go = useMutation({
    mutationFn: () => request("DELETE", `/classes/${k.id}/students/${m.user_id}/submissions`, { submissions: n }),
    onSuccess: () => { notifyOk(`Deleted ${n} submission(s) of ${m.name}.`); onClose(); },
  });
  return (
    <Modal opened onClose={onClose} title="Delete this student's submissions" centered>
      <Stack>
        <Text size="sm">Delete all <b>{n}</b> submission{n === 1 ? "" : "s"} of <b>{m.name}</b> in “{k.title}”? The
          snapshots are deleted for good; submissions are course records - download them first if they may be needed.</Text>
        <ErrorBox error={go.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button color="red" onClick={() => go.mutate()} loading={go.isPending} data-testid="delete-subs-confirm">
            Delete {n} submission{n === 1 ? "" : "s"}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// -- grants of illustrative projects ----------------------------------------------------------------------------------
function GrantsTab({ k, refresh }: { k: ClassInfo; refresh: () => void }) {
  const { data: me } = useMe();
  const [granting, setGranting] = useState(false);
  const withdraw = useMutation({ mutationFn: (g: Grant) => del(`/grants/${g.id}`), onSuccess: refresh, onError: (e) => notifyError(e) });
  const grants = k.grants ?? [];
  return (
    <Stack>
      <Text size="sm" c="dimmed">While the class is open, its students see no illustrative projects. A grant opens one to
        one TA or student (e.g. for their research), in every class, until the teacher who made it or an administrator
        withdraws it.</Text>
      {k.can.grant && k.status !== "closed" && (
        <Group><Button size="xs" onClick={() => setGranting(true)} data-testid="new-grant">Open an illustrative project to…</Button></Group>
      )}
      <Text fw={600} size="sm">Grants made in this class</Text>
      {!grants.length ? <Text size="sm" c="dimmed">No grants in this class.</Text> : (
        <Table fz="sm" data-testid="grants-table">
          <Table.Thead><Table.Tr><Table.Th>Person</Table.Th><Table.Th>Illustrative project</Table.Th><Table.Th>Why</Table.Th>
            <Table.Th>Status</Table.Th><Table.Th>By, when</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {grants.map((g) => (
              <Table.Tr key={g.id}>
                <Table.Td>{g.user}</Table.Td>
                <Table.Td>{g.example}</Table.Td>
                <Table.Td><Text size="xs">{g.reason}</Text></Table.Td>
                <Table.Td><GrantStatus g={g} /></Table.Td>
                <Table.Td><Text size="xs">{g.granted_by}, {formatDate(g.granted_at)}</Text>
                  {!g.in_force && <Text size="xs" c="dimmed">withdrawn by {g.withdrawn_by}, {formatDate(g.withdrawn_at)}</Text>}</Table.Td>
                <Table.Td>{g.in_force && (g.granted_by_id === me?.id || me?.role === "admin")
                  ? <Button size="compact-xs" variant="subtle" color="red" onClick={() => withdraw.mutate(g)}
                    data-testid={`withdraw-${g.id}`}>Withdraw</Button> : null}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {granting && <GrantModal k={k} onClose={() => { setGranting(false); refresh(); }} />}
    </Stack>
  );
}

/** In force / withdrawn. */
export function GrantStatus({ g }: { g: Grant }) {
  return g.in_force ? <Badge variant="light" color="teal" size="sm">in force</Badge>
    : <Badge variant="light" color="gray" size="sm">withdrawn</Badge>;
}

export function GrantModal({ k, onClose, preset }: { k: ClassInfo; onClose: () => void; preset?: number }) {
  const examples = useQuery({ queryKey: ["examples"], queryFn: () => get<{ id: string; name: string; product: string }[]>("/examples") });
  const people = (k.members ?? []).filter((m) => m.status === "active" && m.role !== "teacher");
  const [who, setWho] = useState<string | null>(preset != null ? String(preset) : null);
  const [ex, setEx] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  // an edu site: only what the class's group allows (G7); none opened yet -> say so, and no Grant
  const allowed = k.grantable_examples;
  const choices = (examples.data ?? []).filter((e) => !allowed || allowed.includes(e.id));
  const noneOpened = !!allowed && allowed.length === 0;
  const go = useMutation({
    mutationFn: () => post(`/classes/${k.id}/grants`, { user_id: Number(who), example_id: ex, reason }),
    onSuccess: () => { notifyOk("Granted."); onClose(); },
  });
  return (
    <Modal opened onClose={onClose} title="Open an illustrative project to one person" centered>
      <Stack>
        <Select label="TA or student" value={who} onChange={setWho} searchable data-testid="grant-who"
          data={people.map((m) => ({ value: String(m.user_id), label: `${m.name} (${ROLE_LABEL[m.role]})` }))} />
        <Select label="Illustrative project" value={ex} onChange={setEx} searchable data-testid="grant-example"
          disabled={noneOpened} data={choices.map((e) => ({ value: e.id, label: e.name }))} />
        {noneOpened && <Text size="sm" c="orange" data-testid="grant-none-opened">
          {k.group ?? "The class's group"} has not opened any illustrative projects yet: ask a group admin.</Text>}
        <Textarea label="Why" value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2}
          data-testid="grant-reason" />
        <ErrorBox error={go.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => go.mutate()} loading={go.isPending} disabled={noneOpened || !who || !ex || reason.trim().length < 3}
            data-testid="grant-send">Grant</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// -- downloads & settings --------------------------------------------------------------------------------------------
function SettingsTab({ k, refresh }: { k: ClassInfo; refresh: () => void }) {
  const { data: me } = useMe();
  const [title, setTitle] = useState(k.title);
  const [term, setTerm] = useState(k.term);
  const [deleting, setDeleting] = useState(false);
  const save = useMutation({ mutationFn: () => patch(`/classes/${k.id}`, { title, term }), onSuccess: () => { notifyOk("Saved."); refresh(); } });
  const total = k.submissions_total ?? 0;
  const safe = k.title.replace(/[^A-Za-z0-9._-]+/g, "_");
  const get_ = (fmt: "csv" | "zip") => download(`/classes/${k.id}/submissions.${fmt}`, `${safe}_submissions.${fmt}`).catch(notifyError);
  return (
    <Stack>
      {k.can.export && (
        <Card withBorder>
          <Text fw={600} size="sm">Submissions ({total})</Text>
          <Group mt="xs">
            <Button size="xs" variant="default" onClick={() => get_("csv")} data-testid="download-csv">Download CSV</Button>
            <Button size="xs" variant="default" onClick={() => get_("zip")} data-testid="download-zip">Download all (zip)</Button>
          </Group>
          <Text size="xs" c="dimmed" mt={4}>The zip holds the CSV and, per submission, its files and its calculations (jobs.json).</Text>
        </Card>
      )}
      {k.can.edit && (
        <Card withBorder>
          <Group align="flex-end">
            <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
            <TextInput label="Term" value={term} onChange={(e) => setTerm(e.currentTarget.value)} />
            <Button onClick={() => save.mutate()} loading={save.isPending} disabled={title === k.title && term === k.term}>Save</Button>
          </Group>
        </Card>
      )}
      {k.can.delete && (
        <Card withBorder>
          <Text fw={600} size="sm">Delete the class</Text>
          {total && me?.role !== "admin" ? (
            <Text size="sm" c="dimmed" data-testid="delete-blocked">This class has {total} submission{total === 1 ? "" : "s"}:
              close it instead. Only an administrator can delete a class with submissions.</Text>
          ) : (
            <Group mt="xs"><Button size="xs" color="red" variant="light" onClick={() => setDeleting(true)}
              data-testid="class-delete">Delete…</Button></Group>
          )}
        </Card>
      )}
      {deleting && <DeleteWithSubmissionsModal what="class" title={k.title} total={total} path={`/classes/${k.id}`}
        onDownload={k.can.export ? get_ : undefined} onClose={() => setDeleting(false)} after="/classes" />}
    </Stack>
  );
}

/** Deleting a class or an assignment: without submissions a plain confirmation; with them (admins only) a warning
 * with the downloads and the number of submissions to type. */
export function DeleteWithSubmissionsModal({ what, title, total, path, onDownload, onClose, after }: {
  what: "class" | "assignment"; title: string; total: number; path: string; onDownload?: (fmt: "csv" | "zip") => void;
  onClose: () => void; after: string;
}) {
  const numbersOk = useNumbersValid();
  const [typed, setTyped] = useState<number | string>("");
  const navigate = useNavigate();
  const qc = useQueryClient();
  const go = useMutation({
    mutationFn: () => request("DELETE", path, total ? { submissions: Number(typed) } : {}),
    onSuccess: () => { qc.invalidateQueries(); notifyOk(`Deleted “${title}”.`); onClose(); navigate(after); },
  });
  return (
    <Modal opened onClose={onClose} title={`Delete the ${what} “${title}”`} centered>
      <Stack>
        {total ? (
          <>
            <Alert color="red" p="xs" data-testid="delete-warning"><Text size="sm">It has <b>{total}</b> submission
              {total === 1 ? "" : "s"}: course records, which are deleted with it. Download them first.</Text></Alert>
            {onDownload && <Group><Button size="xs" variant="default" onClick={() => onDownload("csv")}>Download CSV</Button>
              <Button size="xs" variant="default" onClick={() => onDownload("zip")}>Download all (zip)</Button></Group>}
            <NumberField label="Type the number of submissions to confirm" value={typed} onChange={setTyped} min={0}
              data-testid="delete-count" />
          </>
        ) : <Text size="sm">The students' copies stay theirs, as ordinary projects.</Text>}
        <ErrorBox error={go.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button color="red" onClick={() => go.mutate()} loading={go.isPending} disabled={(!!total && Number(typed) !== total) || !numbersOk}
            data-testid="delete-confirm">Delete</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** The name (or the e-mail when there is none), with the e-mail under it only when it differs. */
export function Person({ name, email }: { name: string; email?: string | null }) {
  const p = personLabel(name, email);
  return <>{p.main}{p.sub && <Text size="xs" c="dimmed">{p.sub}</Text>}</>;
}

/** A student's roll number: shown as text; the teacher and TAs change it with the pencil (Save / Cancel, a tick when
 * saved; each change is in the audit log). */
export function RollNumber({ k, m, onSaved }: { k: ClassInfo; m: ClassMemberInfo; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(m.roll_number ?? "");
  const [saved, setSaved] = useState(false);
  const save = useMutation({ mutationFn: () => patch(`/classes/${k.id}/members/${m.user_id}`, { roll_number: value.trim() }),
    onSuccess: () => { setEditing(false); setSaved(true); window.setTimeout(() => setSaved(false), 3000); onSaved(); },
    onError: (e) => notifyError(e) });
  const can = k.can.approve_joins && m.status === "active";
  if (!editing) {
    return (
      <Group gap={4} wrap="nowrap">
        <Text size="xs" data-testid={`roll-text-${m.user_id}`}>{m.roll_number || "-"}</Text>
        {saved && <Text size="xs" c="teal" data-testid={`roll-saved-${m.user_id}`}>✓ saved</Text>}
        {can && <ActionIcon size="xs" variant="subtle" aria-label={`Edit the roll number of ${m.name}`}
          onClick={() => { setValue(m.roll_number ?? ""); setEditing(true); }} data-testid={`roll-edit-${m.user_id}`}>✎</ActionIcon>}
      </Group>
    );
  }
  const changed = value.trim() !== (m.roll_number ?? "");
  return (
    <Group gap={4} wrap="nowrap">
      <TextInput size="xs" w={120} placeholder="roll number" value={value} maxLength={40} autoFocus
        onChange={(e) => setValue(e.currentTarget.value)} data-testid={`roll-${m.user_id}`}
        onKeyDown={(e) => { if (e.key === "Enter" && changed) save.mutate(); if (e.key === "Escape") setEditing(false); }} />
      <Button size="compact-xs" disabled={!changed} loading={save.isPending} onClick={() => save.mutate()}
        data-testid={`roll-save-${m.user_id}`}>Save</Button>
      <Button size="compact-xs" variant="subtle" onClick={() => setEditing(false)} data-testid={`roll-cancel-${m.user_id}`}>Cancel</Button>
    </Group>
  );
}
