// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { Anchor, Badge, Button, Card, Code, Drawer, Group, Modal, ScrollArea, Select, Stack, Table, Tabs, Text, TextInput, Textarea } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { CancelButton, JobStatusBadge, useKindLabel } from "../../components/Jobs";
import { PageTitle } from "../../components/Layout";
import { download, formatDate, formatLimit, get, patch, post, del, TEACHER_REQUEST, type AccessRequest, type AdminUser, type Job, type LimitSpec, type Plan, type Usage } from "../../lib/api";
import { useMe, useRegistry, useSpecs } from "../../lib/hooks";
import { NUMBERS_INVALID, useNumbersValid } from "../../components/NumberField";
import { LimitInput } from "./LimitInput";
import { ExamplesAccessTab } from "./ExamplesTab";
import { ParamSetsTab } from "./ParamSetsTab";
import { ClassesTab } from "./ClassesTab";
import { StudiesTab } from "./StudiesTab";
import { FeedbackTab } from "./FeedbackTab";
import { ServicesTab } from "./ServicesTab";
import { ExamplesSwitch, OverridesBadge } from "./UserPage";
import { Link, useNavigate, useSearchParams } from "react-router";
import { adminGroups, canAdminister } from "../../lib/groups";
import { GroupsTab } from "./GroupsTab";
import { useSite } from "../../lib/site";

type UserRow = AdminUser & { usage: Usage };

/** The Admin page: everything for a site admin; for a group admin (G4-G5) the tabs of their groups - users, Teacher
 * requests, classes, studies, groups and the reports (usage, audit log). Each tab is linkable: /admin?tab=groups. */
export function Admin() {
  const { data: me } = useMe();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "users";
  const setTab = (t: string | null) => setParams(t && t !== "users" ? { tab: t } : {}, { replace: true });
  const site = useSite();
  if (me && !canAdminister(me)) return <Text>Administrators only.</Text>;
  const full = me?.role === "admin";
  const mine = adminGroups(me);
  return (
    <>
      <PageTitle title="Admin">
        {!full && !!mine.length && <Badge size="lg" variant="light" color="indigo" data-testid="group-admin-of">
          Group admin: {mine.map((g) => g.name).join(", ")}</Badge>}
        <Badge size="lg" variant="light" color="gray" data-testid="site-type" title="PRAYOGA_SITE: research, edu or both">
          Site: {site.label}</Badge>
      </PageTitle>
      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <Tabs.List mb="md">
          <Tabs.Tab value="users">Users</Tabs.Tab>
          <Tabs.Tab value="requests">{full ? "Access requests" : "Teacher requests"} <OpenRequestsBadge /></Tabs.Tab>
          {site.classes && <Tabs.Tab value="classes">Classes</Tabs.Tab>}
          {site.classes && <Tabs.Tab value="studies">Studies</Tabs.Tab>}
          <Tabs.Tab value="groups">Groups</Tabs.Tab>
          {full && <Tabs.Tab value="plans">Plans</Tabs.Tab>}
          {full && <Tabs.Tab value="jobs">Running jobs</Tabs.Tab>}
          {full && <Tabs.Tab value="paramsets">Parameter sets</Tabs.Tab>}
          {full && <Tabs.Tab value="examples">Illustrative Projects</Tabs.Tab>}
          {full && <Tabs.Tab value="services">Structure databases</Tabs.Tab>}
          {full && <Tabs.Tab value="feedback">Feedback</Tabs.Tab>}
          <Tabs.Tab value="maintenance">{full ? "Clean-up & reports" : "Reports"}</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="users"><UsersTab full={full} /></Tabs.Panel>
        <Tabs.Panel value="requests"><RequestsTab /></Tabs.Panel>
        <Tabs.Panel value="classes"><ClassesTab full={full} /></Tabs.Panel>
        <Tabs.Panel value="studies"><StudiesTab full={full} /></Tabs.Panel>
        <Tabs.Panel value="groups"><GroupsTab /></Tabs.Panel>
        <Tabs.Panel value="plans"><PlansTab /></Tabs.Panel>
        <Tabs.Panel value="jobs"><AdminJobsTab /></Tabs.Panel>
        <Tabs.Panel value="paramsets"><ParamSetsTab /></Tabs.Panel>
        <Tabs.Panel value="examples"><ExamplesAccessTab /></Tabs.Panel>
        <Tabs.Panel value="services"><ServicesTab /></Tabs.Panel>
        <Tabs.Panel value="feedback"><FeedbackTab /></Tabs.Panel>
        <Tabs.Panel value="maintenance"><MaintenanceTab full={full} /></Tabs.Panel>
      </Tabs>
    </>
  );
}

function OpenRequestsBadge() {
  const q = useQuery({ queryKey: ["admin-requests", "open"], queryFn: () => get<AccessRequest[]>("/admin/access-requests?status=open") });
  return q.data?.length ? <Badge size="xs" color="orange" ml={4}>{q.data.length}</Badge> : null;
}

// -- users ----------------------------------------------------------------------------------------------------
/** The users (a group admin: their groups' members, without the site role). */
function UsersTab({ full = true }: { full?: boolean }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<string | null>("");
  const navigate = useNavigate();
  const users = useQuery({
    queryKey: ["admin-users", q, status],
    queryFn: () => get<UserRow[]>(`/admin/users?q=${encodeURIComponent(q)}&status=${status ?? ""}`),
  });
  return (
    <Card withBorder>
      <Group mb="sm">
        <TextInput placeholder="Search e-mail, name, organization, country" value={q} onChange={(e) => setQ(e.currentTarget.value)} w={260} />
        <Select w={180} value={status} onChange={setStatus} allowDeselect={false}
          data={[{ value: "", label: "All accounts" }, { value: "pending", label: "Waiting for approval" }, { value: "active", label: "Active" }, { value: "disabled", label: "Disabled" }]} />
      </Group>
      <ErrorBox error={users.error} />
      <Table.ScrollContainer minWidth={800}>
        <Table highlightOnHover>
          <Table.Thead>
            <Table.Tr><Table.Th>User</Table.Th><Table.Th>Plan</Table.Th><Table.Th>Status</Table.Th>{full && <Table.Th>Site role</Table.Th>}
              <Table.Th>Storage</Table.Th><Table.Th>CPU this month</Table.Th><Table.Th>Last login</Table.Th></Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {users.data?.map((u) => (
              <Table.Tr key={u.id} style={{ cursor: "pointer" }} onClick={() => navigate(`/admin/users/${u.id}`)} data-testid="admin-user-row">
                <Table.Td><Anchor component={Link} to={`/admin/users/${u.id}`} size="sm" fw={500} onClick={(e) => e.stopPropagation()}>{u.name || u.email}</Anchor><Text size="xs" c="dimmed">{u.email}</Text>
                  {(u.organization || u.country) && <Text size="xs" c="dimmed">{[u.organization, u.country].filter(Boolean).join(" · ")}</Text>}</Table.Td>
                <Table.Td>{u.plan_name}<OverridesBadge n={Object.keys(u.overrides).length} /></Table.Td>
                <Table.Td><Badge variant="light" color={u.status === "active" ? "teal" : u.status === "pending" ? "orange" : "gray"}>{u.status}</Badge></Table.Td>
                {full && <Table.Td>{u.role === "admin" ? "Site admin" : "User"}</Table.Td>}
                <Table.Td>{u.usage.storage_mb.toFixed(1)} MB · {u.usage.files} files</Table.Td>
                <Table.Td>{u.usage.cpu_hours_month.toFixed(2)} CPU-h</Table.Td>
                <Table.Td>{formatDate(u.last_login, true)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Card>
  );
}

// -- access requests ------------------------------------------------------------------------------------------
function RequestsTab() {
  const [status, setStatus] = useState<string | null>("open");
  const q = useQuery({ queryKey: ["admin-requests", status], queryFn: () => get<AccessRequest[]>(`/admin/access-requests?status=${status ?? ""}`) });
  const specs = useSpecs();
  const [deciding, setDeciding] = useState<AccessRequest | null>(null);
  return (
    <Card withBorder>
      <Select mb="sm" w={200} value={status} onChange={setStatus} allowDeselect={false}
        data={[{ value: "open", label: "Open" }, { value: "approved", label: "Approved" }, { value: "rejected", label: "Rejected" }, { value: "", label: "All" }]} />
      {!q.data?.length ? <Text c="dimmed" size="sm">No requests.</Text> : (
        <Table.ScrollContainer minWidth={700}>
          <Table>
            <Table.Thead><Table.Tr><Table.Th>User</Table.Th><Table.Th>Asks for</Table.Th><Table.Th>Why</Table.Th><Table.Th>When</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {q.data.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{r.user_email}</Table.Td>
                  <Table.Td>{requestLabel(r.limit_key, specs)}{r.requested_value ? `: ${r.requested_value}` : ""}</Table.Td>
                  <Table.Td><Text size="sm" lineClamp={3}>{r.message}</Text></Table.Td>
                  <Table.Td>{formatDate(r.created_at)}</Table.Td>
                  <Table.Td>{r.status === "open" ? <Button size="xs" onClick={() => setDeciding(r)}>Decide</Button> : <Badge variant="light">{r.status}</Badge>}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {deciding && <DecideModal req={deciding} spec={specs[deciding.limit_key]} onClose={() => setDeciding(null)} />}
    </Card>
  );
}

/** What an access request asks for: a limit's label, or "Teacher (make classes)". */
export function requestLabel(key: string, specs: Record<string, LimitSpec>): string {
  return key === TEACHER_REQUEST ? "Teacher (make classes)" : specs[key]?.label ?? key;
}

export function DecideModal({ req, spec, onClose }: { req: AccessRequest; spec?: LimitSpec; onClose: () => void }) {
  const numbersOk = useNumbersValid();
  const [value, setValue] = useState<unknown>(spec?.kind === "bool" ? true : req.requested_value != null ? Number(req.requested_value) : undefined);
  const [note, setNote] = useState("");
  const qc = useQueryClient();
  // The account's "Illustrative projects: open / closed" (pre-set from the registration tick box), saved with the decision.
  const user = useQuery({ queryKey: ["admin-user", req.user_id], queryFn: () => get<AdminUser>(`/admin/users/${req.user_id}`) });
  const [closed, setClosed] = useState<boolean | null>(null);
  const shown = user.data ? { ...user.data, examples_closed: closed ?? !!user.data.examples_closed } : null;
  const m = useMutation({
    mutationFn: async (approve: boolean) => {
      if (user.data && closed !== null && closed !== !!user.data.examples_closed)
        await patch(`/admin/users/${req.user_id}`, { examples_closed: closed });
      return post(`/admin/access-requests/${req.id}`, { approve, value: approve ? value : null, note });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-requests"] });
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      qc.invalidateQueries({ queryKey: ["admin-user", req.user_id] });
      onClose();
    },
  });
  return (
    <Modal opened onClose={onClose} title="Access request" centered>
      <Stack>
        <Text size="sm"><b>{req.user_email}</b> asks for <b>{requestLabel(req.limit_key, spec ? { [req.limit_key]: spec } : {})}</b>{req.requested_value ? `: ${req.requested_value}` : ""}.</Text>
        {req.limit_key === TEACHER_REQUEST && <Text size="xs" c="dimmed">Approving it lets them make classes and hand out
          assignments (Teacher, on their user page).</Text>}
        {req.message && <Text size="sm" c="dimmed" style={{ whiteSpace: "pre-wrap" }}>{req.message}</Text>}
        {spec && (
          <Group>
            <Text size="sm">Grant:</Text>
            <LimitInput spec={spec} value={value} onChange={setValue} />
          </Group>
        )}
        {shown && <ExamplesSwitch user={shown} onChange={setClosed} />}
        <Textarea label="Note to the user (optional)" value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} />
        <ErrorBox error={m.error} />
        <Group justify="flex-end">
          <Button color="red" variant="light" loading={m.isPending} onClick={() => m.mutate(false)}>Reject</Button>
          <Button disabled={!numbersOk} title={numbersOk ? undefined : NUMBERS_INVALID} loading={m.isPending} onClick={() => m.mutate(true)}>Approve</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// -- plans ----------------------------------------------------------------------------------------------------
function PlansTab() {
  const { data: reg } = useRegistry();
  const plans = useQuery({ queryKey: ["admin-plans"], queryFn: () => get<Plan[]>("/admin/plans") });
  const [editing, setEditing] = useState<Plan | null>(null);
  const [creating, setCreating] = useState(false);
  const specs = reg?.limits ?? [];
  return (
    <Card withBorder>
      <Group justify="space-between" mb="sm">
        <Text size="sm" c="dimmed">Changes to a plan apply at once to everyone on it (personal overrides stay).</Text>
        <Button size="xs" onClick={() => setCreating(true)}>New plan</Button>
      </Group>
      <Table.ScrollContainer minWidth={600}>
        <Table striped withTableBorder>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>Limit</Table.Th>
              {plans.data?.map((p) => (
                <Table.Th key={p.key}>
                  <Group gap={6}>
                    {p.name} <Text span size="xs" c="dimmed">({p.users} users)</Text>
                    <Button size="compact-xs" variant="subtle" onClick={() => setEditing(p)}>Edit</Button>
                  </Group>
                </Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {specs.map((s) => (
              <Table.Tr key={s.key}>
                <Table.Td><Text size="sm">{s.label}</Text></Table.Td>
                {plans.data?.map((p) => <Table.Td key={p.key}><Text size="sm">{formatLimit(s, p.limits[s.key] ?? s.fallback)}</Text></Table.Td>)}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {editing && <PlanEditor plan={editing} specs={specs} onClose={() => setEditing(null)} />}
      <NewPlanModal opened={creating} onClose={() => setCreating(false)} plans={plans.data ?? []} />
    </Card>
  );
}

function PlanEditor({ plan, specs, onClose }: { plan: Plan; specs: LimitSpec[]; onClose: () => void }) {
  const numbersOk = useNumbersValid();
  const [name, setName] = useState(plan.name);
  const [values, setValues] = useState<Record<string, unknown>>({ ...plan.limits });
  const qc = useQueryClient();
  const changed = useMemo(() => Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== undefined && v !== plan.limits[k])), [values, plan]);
  const save = useMutation({
    mutationFn: () => patch(`/admin/plans/${plan.key}`, { name, limits: changed }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-plans"] }); qc.invalidateQueries({ queryKey: ["me"] }); notifyOk("Plan saved."); onClose(); },
  });
  const remove = useMutation({
    mutationFn: () => del(`/admin/plans/${plan.key}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-plans"] }); onClose(); },
    onError: (e) => notifyError(e),
  });
  return (
    <Drawer opened onClose={onClose} position="right" size="lg" title={`Plan: ${plan.name}`}>
      <Stack>
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} />
        <ScrollArea.Autosize mah="60vh">
          <Table withTableBorder>
            <Table.Tbody>
              {specs.map((s) => (
                <Table.Tr key={s.key}>
                  <Table.Td w="50%"><Text size="sm">{s.label}</Text></Table.Td>
                  <Table.Td><LimitInput spec={s} value={values[s.key] ?? s.fallback} onChange={(v) => setValues((o) => ({ ...o, [s.key]: v }))} /></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </ScrollArea.Autosize>
        <ErrorBox error={save.error} />
        <Group justify="space-between">
          {!["base", "advanced"].includes(plan.key)
            ? <Button color="red" variant="subtle" onClick={() => remove.mutate()} loading={remove.isPending}>Delete plan</Button>
            : <span />}
          <Group>
            <Button variant="default" onClick={onClose}>Cancel</Button>
            <Button disabled={!numbersOk} title={numbersOk ? undefined : NUMBERS_INVALID} onClick={() => save.mutate()} loading={save.isPending}>Save {Object.keys(changed).length ? `(${Object.keys(changed).length} changes)` : ""}</Button>
          </Group>
        </Group>
      </Stack>
    </Drawer>
  );
}

function NewPlanModal({ opened, onClose, plans }: { opened: boolean; onClose: () => void; plans: Plan[] }) {
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [copy, setCopy] = useState<string | null>("base");
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: () => post("/admin/plans", { key, name, copy_from: copy }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-plans"] }); onClose(); setKey(""); setName(""); },
  });
  return (
    <Modal opened={opened} onClose={onClose} title="New plan" centered>
      <Stack>
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} placeholder="e.g. Partner institute" />
        <TextInput label="Key" description="lower case letters, digits, - and _" value={key} onChange={(e) => setKey(e.currentTarget.value.toLowerCase())} />
        <Select label="Start from" value={copy} onChange={setCopy} data={plans.map((p) => ({ value: p.key, label: p.name }))} allowDeselect={false} />
        <ErrorBox error={m.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => m.mutate()} loading={m.isPending} disabled={!key || !name}>Create</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// -- jobs, clean-up, reports ----------------------------------------------------------------------------------
function AdminJobsTab() {
  const label = useKindLabel();
  const q = useQuery({ queryKey: ["admin-jobs"], queryFn: () => get<Job[]>("/admin/jobs?active=true"), refetchInterval: 5000 });
  return (
    <Card withBorder>
      {!q.data?.length ? <Text c="dimmed" size="sm">No jobs are running or queued.</Text> : (
        <Table>
          <Table.Thead><Table.Tr><Table.Th>Job</Table.Th><Table.Th>User id</Table.Th><Table.Th>Status</Table.Th><Table.Th>Queue</Table.Th><Table.Th>Progress</Table.Th><Table.Th>Submitted</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {q.data.map((j) => (
              <Table.Tr key={j.id}>
                <Table.Td>{label(j.kind)}</Table.Td>
                <Table.Td>{j.owner_id}</Table.Td>
                <Table.Td><JobStatusBadge status={j.status} /></Table.Td>
                <Table.Td>{j.queue}</Table.Td>
                <Table.Td>{Math.round(j.progress * 100)}%</Table.Td>
                <Table.Td>{formatDate(j.created_at, true)}</Table.Td>
                <Table.Td><CancelButton job={j} admin /></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Card>
  );
}

type AuditRow = { id: number; at: string; actor_id: number | null; action: string; target: string; detail: Record<string, unknown> };

function MaintenanceTab({ full = true }: { full?: boolean }) {
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const clean = useMutation({ mutationFn: (dry: boolean) => post(`/admin/cleanup?dry_run=${dry}`), onSuccess: setReport, onError: (e) => notifyError(e) });
  const audit = useQuery({ queryKey: ["admin-audit"], queryFn: () => get<AuditRow[]>("/admin/audit?limit=200") });
  return (
    <Stack>
      {!full && <Card withBorder><Group justify="space-between"><Text size="sm">The usage of your groups' members, and the audit
        log of your groups below.</Text><Button variant="default" onClick={() => download("/admin/usage.csv", "prayoga_usage.csv")
        .catch(notifyError)} data-testid="usage-csv">Usage report (CSV)</Button></Group></Card>}
      {full && <Card withBorder>
        <Text fw={600}>Clean-up</Text>
        <Text size="sm" c="dimmed" mb="sm">Runs every night at 02:00 IST. "Check" shows what would be deleted without changing anything.</Text>
        <Group>
          <Button variant="default" onClick={() => clean.mutate(true)} loading={clean.isPending}>Check</Button>
          <Button color="red" variant="light" onClick={() => clean.mutate(false)} loading={clean.isPending}>Run now</Button>
          <Button variant="default" onClick={() => download("/admin/usage.csv", "prayoga_usage.csv").catch(notifyError)}>Usage report (CSV)</Button>
        </Group>
        {report && <Code block mt="sm">{JSON.stringify(report, null, 2)}</Code>}
      </Card>}
      <Card withBorder>
        <Text fw={600} mb="xs">Audit log (latest 200)</Text>
        <Table.ScrollContainer minWidth={700}>
          <Table verticalSpacing={4}>
            <Table.Thead><Table.Tr><Table.Th>When</Table.Th><Table.Th>Who</Table.Th><Table.Th>Action</Table.Th><Table.Th>Target</Table.Th><Table.Th>Details</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {audit.data?.map((a) => (
                <Table.Tr key={a.id}>
                  <Table.Td><Text size="xs">{formatDate(a.at, true)}</Text></Table.Td>
                  <Table.Td><Text size="xs">{a.actor_id ?? "system"}</Text></Table.Td>
                  <Table.Td><Text size="xs">{a.action}</Text></Table.Td>
                  <Table.Td><Text size="xs">{a.target}</Text></Table.Td>
                  <Table.Td><Text size="xs" c="dimmed" lineClamp={2}>{JSON.stringify(a.detail)}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
    </Stack>
  );
}

