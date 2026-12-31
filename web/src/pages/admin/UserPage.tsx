// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> Users -> a user (/admin/users/<id>): who the user is and what they use, the account actions, their groups
// (G5: the roles in each, add / remove), and the tabs - Plan & limits (personal overrides by module, one Save for the
// page), Projects (own and shared: open read-only, files, delete with a reason), Jobs (running first, with Cancel),
// Activity (the audit log about the user), Grants, Grants made, Classes (taught or assisted) and Studies (coordinated).
// A group admin sees the members of their groups: the account's status, the roles in their groups, Activity (their
// groups' entries), Grants, Classes and Studies of their groups. Each tab is linkable: ?tab=classes.
import { Accordion, Alert, Anchor, Badge, Button, Card, CloseButton, Group, Select, SimpleGrid, Stack, Switch, Table, Tabs, Text, Textarea, Tooltip } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { CancelButton, JobStatusBadge, useKindLabel } from "../../components/Jobs";
import { PageTitle } from "../../components/Layout";
import { del, formatDate, post, formatDuration, formatLimit, get, patch, type AdminUser, type Grant, type Job, type LimitSpec, type Plan, type Usage } from "../../lib/api";
import { useMe, useRegistry } from "../../lib/hooks";
import { useNumbersValid } from "../../components/NumberField";
import { LimitInput, planValueLabel } from "./LimitInput";
import { GrantStatus } from "../classes/ClassPage";
import { UserProjects } from "./UserProjects";
import { useSite } from "../../lib/site";
import { adminGroups, canAdminister, roleWords, type GroupInfo } from "../../lib/groups";
import type { StudyInfo } from "../classes/Study";
import type { AdminClassRow } from "./ClassesTab";
import { ClassTable, StudyTable } from "./GroupPage";

type UserRow = AdminUser & { usage: Usage; last_login?: string | null; created_at?: string };
type AdminJob = Job & { project_name: string | null };
type Activity = { id: number; at: string; actor_id: number | null; actor: string | null; action: string; target: string;
  detail: Record<string, unknown> };

/** The groups of the Plan & limits tab, by the limits' product (anything else: "Other"). */
export const LIMIT_GROUPS: { title: string; products: string[] }[] = [
  { title: "DFT", products: ["dft"] },
  { title: "Tight Binding: SKFitter", products: ["skfitter"] },
  { title: "Tight Binding: Wannier functions", products: ["wannier"] },
  { title: "Properties", products: ["properties"] },
  { title: "NEGF Transport", products: ["negf"] },
  { title: "General: storage and jobs", products: ["storage", "platform"] },
];

/** "+N" next to a plan: the user's personal limits (overrides). */
export function OverridesBadge({ n }: { n: number }) {
  if (!n) return null;
  return (
    <Tooltip label={`${n} personal limit${n === 1 ? "" : "s"} set for this user, different from the plan's (Plan & limits)`}>
      <Badge ml={4} size="xs" variant="outline" data-testid="overrides-badge">+{n}</Badge>
    </Tooltip>
  );
}

export function UserPage() {
  const numbersOk = useNumbersValid();
  const { id = "" } = useParams();
  const userId = Number(id);
  const { data: me } = useMe();
  const site = useSite();
  const full = me?.role === "admin";
  const [params, setParams] = useSearchParams();
  const home = full ? "limits" : "activity";
  const tab = params.get("tab") ?? home;
  const classes = useQuery({ queryKey: ["admin-user-classes", userId], enabled: Number.isFinite(userId) && site.classes,
    queryFn: () => get<AdminClassRow[]>(`/admin/users/${userId}/classes`) });
  const studies = useQuery({ queryKey: ["admin-user-studies", userId], enabled: Number.isFinite(userId) && site.classes,
    queryFn: () => get<StudyInfo[]>(`/admin/users/${userId}/studies`) });
  const [roleGroup, setRoleGroup] = useState<string | null>(null);
  const roleGroupId = useRef<string | null>(null);         // the group the switches act in (set below, once known)
  const user = useQuery({ queryKey: ["admin-user", userId], queryFn: () => get<UserRow>(`/admin/users/${userId}`),
    enabled: Number.isFinite(userId) });
  const plans = useQuery({ queryKey: ["admin-plans"], queryFn: () => get<Plan[]>("/admin/plans"), enabled: me?.role === "admin" });
  const qc = useQueryClient();
  const [plan, setPlan] = useState<string | null>(null);
  const [role, setRole] = useState<string | null>(null);
  const [overrides, setOverrides] = useState<Record<string, unknown>>({});
  useEffect(() => {
    if (user.data) {
      setPlan(user.data.plan);
      setRole(user.data.role);
      setOverrides({ ...user.data.overrides });
    }
  }, [user.data]);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["admin-users"] });
    qc.invalidateQueries({ queryKey: ["group"] });
    qc.invalidateQueries({ queryKey: ["admin-user", userId] });
    qc.invalidateQueries({ queryKey: ["admin-user-activity", userId] });
    qc.invalidateQueries({ queryKey: ["me"] });
  };
  const save = useMutation({
    mutationFn: () => patch(`/admin/users/${userId}`, { plan, role, overrides }),
    onSuccess: () => { notifyOk("Saved."); refresh(); },
  });
  const setStatus = useMutation({
    mutationFn: (status: string) => patch(`/admin/users/${userId}`, { status }),
    onSuccess: (_r, s) => { notifyOk(s === "active" ? "The account is active." : "The account is suspended."); refresh(); },
    onError: (e) => notifyError(e),
  });
  const setTeacher = useMutation({
    mutationFn: (teacher: boolean) => patch(`/admin/users/${userId}`, { teacher, ...(roleGroupId.current ? { group_id: roleGroupId.current } : {}) }),
    onSuccess: (_r, t) => { notifyOk(t ? "Teacher: they can make classes." : "No longer a teacher."); refresh(); },
    onError: (e) => notifyError(e),
  });
  const setCoordinator = useMutation({
    mutationFn: (on: boolean) => patch(`/admin/users/${userId}`, { study_coordinator: on, ...(roleGroupId.current ? { group_id: roleGroupId.current } : {}) }),
    onSuccess: (_r, on) => { notifyOk(on ? "Study coordinator: assign them to classes under Admin → Classes." : "No longer a study coordinator."); refresh(); },
    onError: (e) => notifyError(e),
  });
  const setClosed = useMutation({
    mutationFn: (closed: boolean) => patch(`/admin/users/${userId}`, { examples_closed: closed }),
    onSuccess: (_r, c) => { notifyOk(c ? "Illustrative projects closed for this account." : "Illustrative projects open for this account."); refresh(); },
    onError: (e) => notifyError(e),
  });
  if (me && !canAdminister(me)) return <Text>Administrators only.</Text>;
  if (user.error) return <ErrorBox error={user.error} />;
  const u = user.data;
  if (!u) return null;
  // the Teacher / Study coordinator switches act in one group: the user's (full) groups the viewer manages
  const mine = new Set(adminGroups(me).map((g) => g.id));
  const roleGroups = (u.groups ?? []).filter((g) => g.status === "active" && !g.student_only && (full || mine.has(g.id)));
  // preselected: a group the viewer administers, else the first (17 Dec), so the switches are never greyed out
  const rg = roleGroups.find((g) => g.id === roleGroup) ?? roleGroups.find((g) => mine.has(g.id)) ?? roleGroups[0];
  const inGroup = roleGroups.length > 1 ? rg : undefined;              // the switches show this group's roles
  const teacherOn = inGroup ? inGroup.teacher : !!u.is_teacher;
  const coordinatorOn = inGroup ? inGroup.study_coordinator : !!u.is_study_coordinator;
  const where = rg ? ` in ${rg.name}` : "";
  roleGroupId.current = roleGroups.length > 1 ? rg?.id ?? null : null;
  const showClasses = !!classes.data?.length || !!u.is_teacher;
  const showStudies = !!studies.data?.length || !!u.is_study_coordinator;
  const dirty = plan !== u.plan || role !== u.role
    || JSON.stringify(Object.entries(overrides).sort()) !== JSON.stringify(Object.entries(u.overrides).sort());
  return (
    <Stack>
      <PageTitle title={u.name || u.email}>
        <Button variant="default" component={Link} to="/admin">All users</Button>
        {full && <Button onClick={() => save.mutate()} loading={save.isPending} disabled={(!dirty) || !numbersOk} data-testid="user-save">Save changes</Button>}
      </PageTitle>
      <Card withBorder data-testid="user-header">
        <SimpleGrid cols={{ base: 1, md: 3 }}>
          <Stack gap={2}>
            <Text size="sm">{u.email}</Text>
            <Text size="sm" c="dimmed" data-testid="user-affiliation">{[u.organization, u.country].filter(Boolean).join(" · ") || "-"}</Text>
            <Text size="xs" c="dimmed">joined {formatDate(u.created_at)} · last login {formatDate(u.last_login, true)}</Text>
          </Stack>
          <Stack gap={2}>
            <Group gap={6}><Text size="sm" c="dimmed">Plan</Text><Text size="sm">{u.plan_name}</Text>
              <OverridesBadge n={Object.keys(u.overrides).length} /></Group>
            <Group gap={6}><Text size="sm" c="dimmed">Status</Text>
              <Badge variant="light" color={u.status === "active" ? "teal" : u.status === "pending" ? "orange" : "gray"}
                data-testid="user-status">{u.status}</Badge></Group>
            {full && <Group gap={6}><Text size="sm" c="dimmed">Site role</Text><Text size="sm">{u.role === "admin" ? "Site admin" : "User"}</Text></Group>}
          </Stack>
          <Stack gap={2}>
            <Text size="sm"><Text span c="dimmed">Storage </Text>{u.usage.storage_mb.toFixed(1)} MB · {u.usage.files} files</Text>
            <Text size="sm"><Text span c="dimmed">CPU this month </Text>{u.usage.cpu_hours_month.toFixed(2)} CPU-h</Text>
            <Text size="sm" data-testid="user-projects-count"><Text span c="dimmed">Projects </Text>
              {u.usage.projects_owned ?? u.usage.projects}
              {u.usage.projects_owned != null && u.usage.projects_owned !== u.usage.projects && (
                <Tooltip label="Copies of illustrative projects (Open as my project) and submitted snapshots do not count against the plan's project limit">
                  <Text span c="dimmed"> ({u.usage.projects} count against the plan)</Text>
                </Tooltip>)}
              {" "}· jobs running {u.usage.jobs_active}</Text>
          </Stack>
        </SimpleGrid>
        <Group mt="sm" gap="sm" align="flex-end">
          {u.status === "pending" && <Button size="xs" color="teal" loading={setStatus.isPending}
            onClick={() => setStatus.mutate("active")} data-testid="user-approve">Approve</Button>}
          {u.status === "active" && <Button size="xs" variant="light" color="red" loading={setStatus.isPending}
            onClick={() => setStatus.mutate("disabled")} data-testid="user-suspend">Suspend</Button>}
          {u.status === "disabled" && <Button size="xs" variant="light" loading={setStatus.isPending}
            onClick={() => setStatus.mutate("active")} data-testid="user-reactivate">Reactivate</Button>}
          {site.classes && roleGroups.length > 1 && <Select size="xs" label="Roles in" w={180} value={rg?.id ?? null}
            onChange={setRoleGroup} placeholder="choose the group" data-testid="user-role-group"
            data={roleGroups.map((g) => ({ value: g.id, label: g.name }))} />}
          {site.classes && <Switch size="sm" label={`Teacher (makes classes)${where}`} checked={teacherOn} data-testid="user-teacher"
            disabled={setTeacher.isPending} onChange={(e) => setTeacher.mutate(e.currentTarget.checked)} />}
          {full && <ExamplesSwitch user={u} busy={setClosed.isPending} onChange={(c) => setClosed.mutate(c)} />}
          {site.classes && <Switch size="sm" label={`Study coordinator${where}`} checked={coordinatorOn} data-testid="user-coordinator"
            disabled={setCoordinator.isPending} onChange={(e) => setCoordinator.mutate(e.currentTarget.checked)} />}
          {full && <Select size="xs" label="Plan" w={180} value={plan} onChange={setPlan} allowDeselect={false} data-testid="user-plan"
            data={(plans.data ?? []).map((p) => ({ value: p.key, label: p.name }))} />}
          {full && <Select size="xs" label="Site role" w={160} value={role} onChange={setRole} allowDeselect={false} data-testid="user-role"
            data={[{ value: "user", label: "User" }, { value: "admin", label: "Site admin" }]} />}
          {dirty && <Text size="xs" c="orange">Unsaved changes: Save changes (top) saves the plan, role and limits.</Text>}
        </Group>
        <ErrorBox error={save.error} />
        <UserGroups u={u} full={full} manageable={mine} onChange={refresh} />
      </Card>
      <Tabs value={tab} onChange={(t) => setParams(t && t !== home ? { tab: t } : {}, { replace: true })} keepMounted={false}>
        <Tabs.List>
          {full && <Tabs.Tab value="limits">Plan & limits</Tabs.Tab>}
          {full && <Tabs.Tab value="projects">Projects</Tabs.Tab>}
          {full && <Tabs.Tab value="jobs">Jobs</Tabs.Tab>}
          <Tabs.Tab value="activity">Activity</Tabs.Tab>
          <Tabs.Tab value="grants">Grants</Tabs.Tab>
          <Tabs.Tab value="grants-made">Grants made</Tabs.Tab>
          {site.classes && showClasses && <Tabs.Tab value="classes">Classes</Tabs.Tab>}
          {site.classes && showStudies && <Tabs.Tab value="studies">Studies</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="limits" pt="md">
          <LimitsTab planLimits={plans.data?.find((p) => p.key === plan)?.limits ?? {}} overrides={overrides} setOverrides={setOverrides} />
        </Tabs.Panel>
        <Tabs.Panel value="projects" pt="md"><UserProjects userId={userId} /></Tabs.Panel>
        <Tabs.Panel value="jobs" pt="md"><JobsTab userId={userId} /></Tabs.Panel>
        <Tabs.Panel value="activity" pt="md"><ActivityTab userId={userId} /></Tabs.Panel>
        <Tabs.Panel value="grants" pt="md"><GrantsTab userId={userId} /></Tabs.Panel>
        <Tabs.Panel value="grants-made" pt="md"><GrantsMadeTab userId={userId} /></Tabs.Panel>
        <Tabs.Panel value="classes" pt="md"><ClassTable rows={classes.data} error={classes.error} testId="user-classes" roles /></Tabs.Panel>
        <Tabs.Panel value="studies" pt="md"><StudyTable rows={studies.data} error={studies.error} testId="user-studies" /></Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

function LimitsTab({ planLimits, overrides, setOverrides }: { planLimits: Record<string, unknown>;
  overrides: Record<string, unknown>; setOverrides: (f: (o: Record<string, unknown>) => Record<string, unknown>) => void }) {
  const { data: reg } = useRegistry();
  const specs = reg?.limits ?? [];
  const groups = useMemo(() => {
    const known = new Set(LIMIT_GROUPS.flatMap((g) => g.products));
    const out = LIMIT_GROUPS.map((g) => ({ title: g.title, specs: specs.filter((s) => g.products.includes(s.product)) }));
    const other = specs.filter((s) => !known.has(s.product));
    return [...out, ...(other.length ? [{ title: "Other", specs: other }] : [])].filter((g) => g.specs.length);
  }, [specs]);
  const count = (list: LimitSpec[]) => list.filter((s) => overrides[s.key] !== undefined).length;
  const [open, setOpen] = useState<string[]>([]);
  useEffect(() => {                                    // the groups with personal limits open first
    if (groups.length && !open.length) setOpen(groups.filter((g) => count(g.specs)).map((g) => g.title));
  }, [groups.length]);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Stack gap="xs">
      <Text size="xs" c="dimmed">Leave a limit on "Plan" to use the plan's value; a value set here applies to this user only.
        Save changes (top of the page) saves every group.</Text>
      <Accordion multiple value={open} onChange={setOpen} variant="separated" data-testid="limit-groups">
        {groups.map((g) => (
          <Accordion.Item key={g.title} value={g.title}>
            <Accordion.Control>
              <Group gap="xs"><Text fw={600} size="sm">{g.title}</Text>
                {count(g.specs) > 0 && <Badge size="xs" variant="light">{count(g.specs)} personal</Badge>}</Group>
            </Accordion.Control>
            <Accordion.Panel>
              <Table withTableBorder>
                <Table.Tbody>
                  {g.specs.map((s) => {
                    const own = overrides[s.key];
                    const planValue = planLimits[s.key] ?? s.fallback;
                    return (
                      <Table.Tr key={s.key} data-testid={`limit-${s.key}`}>
                        <Table.Td w="40%"><Text size="sm">{s.label}</Text></Table.Td>
                        <Table.Td w="30%">
                          <LimitInput spec={s} value={own} inheritLabel={planValueLabel(s, planValue)}
                            onChange={(v) => setOverrides((o) => {
                              const n = { ...o };
                              if (v === undefined) delete n[s.key]; else n[s.key] = v;
                              return n;
                            })} />
                        </Table.Td>
                        <Table.Td>{own !== undefined && (
                          <Text size="xs" c="orange" data-testid={`differs-${s.key}`}>
                            plan: {formatLimit(s, planValue)} → this user: {formatLimit(s, own)}</Text>)}</Table.Td>
                      </Table.Tr>
                    );
                  })}
                </Table.Tbody>
              </Table>
            </Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
    </Stack>
  );
}

function JobsTab({ userId }: { userId: number }) {
  const label = useKindLabel();
  const jobs = useQuery({ queryKey: ["admin-user-jobs", userId], queryFn: () => get<AdminJob[]>(`/admin/users/${userId}/jobs`),
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 5000 : false) });
  if (jobs.error) return <ErrorBox error={jobs.error} />;
  if (!jobs.data) return null;
  if (!jobs.data.length) return <Text size="sm" c="dimmed">No jobs.</Text>;
  return (
    <Table striped withTableBorder fz="xs" data-testid="admin-user-jobs">
      <Table.Thead><Table.Tr><Table.Th>Calculation</Table.Th><Table.Th>Status</Table.Th><Table.Th>Project</Table.Th>
        <Table.Th>Started</Table.Th><Table.Th>CPU time</Table.Th><Table.Th /></Table.Tr></Table.Thead>
      <Table.Tbody>
        {jobs.data.map((j) => (
          <Table.Tr key={j.id}>
            <Table.Td><Anchor component={Link} to={`/jobs/${j.id}`} fz="xs">{label(j.kind)}</Anchor></Table.Td>
            <Table.Td><JobStatusBadge status={j.status} /></Table.Td>
            <Table.Td>{j.project_id ? <Anchor component={Link} to={`/projects/${j.project_id}`} fz="xs">{j.project_name ?? "open"}</Anchor> : "-"}</Table.Td>
            <Table.Td>{formatDate(j.started_at ?? j.created_at, true)}</Table.Td>
            <Table.Td>{j.cpu_seconds ? formatDuration(j.cpu_seconds) : "-"}</Table.Td>
            <Table.Td><CancelButton job={j} admin /></Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}

function ActivityTab({ userId }: { userId: number }) {
  const rows = useQuery({ queryKey: ["admin-user-activity", userId],
    queryFn: () => get<Activity[]>(`/admin/users/${userId}/activity`) });
  if (rows.error) return <ErrorBox error={rows.error} />;
  if (!rows.data) return null;
  if (!rows.data.length) return <Text size="sm" c="dimmed">Nothing recorded yet.</Text>;
  return (
    <Stack gap="xs">
      <Alert color="gray" p="xs"><Text size="xs">What the user did, what administrators did to their account, projects and files
        (including looking at their projects), and changes to their projects' members; newest first.</Text></Alert>
      <Table striped withTableBorder fz="xs" data-testid="admin-user-activity">
        <Table.Thead><Table.Tr><Table.Th>When</Table.Th><Table.Th>Who</Table.Th><Table.Th>What</Table.Th>
          <Table.Th>On</Table.Th><Table.Th>Details</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {rows.data.map((a) => (
            <Table.Tr key={a.id}>
              <Table.Td>{formatDate(a.at, true)}</Table.Td>
              <Table.Td>{a.actor ?? (a.actor_id ? `user ${a.actor_id}` : "the system")}</Table.Td>
              <Table.Td><Text size="xs" ff="monospace">{a.action}</Text></Table.Td>
              <Table.Td><Text size="xs" ff="monospace">{a.target}</Text></Table.Td>
              <Table.Td><Text size="xs" c="dimmed">{Object.entries(a.detail ?? {}).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ")}</Text></Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  );
}

/** The account switch "Illustrative projects: open / closed" (also in the approval dialog of Access requests). */
export function ExamplesSwitch({ user, busy, onChange }: { user: AdminUser; busy?: boolean; onChange: (closed: boolean) => void }) {
  const label = `Illustrative projects: ${user.examples_closed ? "closed" : "open"}`;
  return (
    <Stack gap={0}>
      <Switch size="sm" label={label} checked={!user.examples_closed} disabled={busy} data-testid="user-examples"
        onChange={(e) => onChange(!e.currentTarget.checked)} />
      {user.student_signup && <Text size="xs" c="dimmed" data-testid="user-student-signup">
        Ticked "I'm joining PRAYOGA as a student in a course" at registration</Text>}
    </Stack>
  );
}

/** The illustrative projects opened to this user by grants (classes, or an administrator): in force and withdrawn,
 *  with Withdraw, and a grant outside any class. */
function GrantsTab({ userId }: { userId: number }) {
  const qc = useQueryClient();
  const rows = useQuery({ queryKey: ["admin-user-grants", userId], queryFn: () => get<Grant[]>(`/admin/users/${userId}/grants`) });
  return (
    <Stack>
      <GrantsTable userId={userId} rows={rows.data} error={rows.error} />
      <AdminGrant userId={userId} onDone={() => qc.invalidateQueries({ queryKey: ["admin-user-grants", userId] })} />
    </Stack>
  );
}

function AdminGrant({ userId, onDone }: { userId: number; onDone: () => void }) {
  const examples = useQuery({ queryKey: ["examples"], queryFn: () => get<{ id: string; name: string }[]>("/examples") });
  const [ex, setEx] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const go = useMutation({
    mutationFn: () => post(`/admin/users/${userId}/grants`, { example_id: ex, reason }),
    onSuccess: () => { notifyOk("Granted."); setEx(null); setReason(""); onDone(); }, onError: (e) => notifyError(e),
  });
  return (
    <Group align="flex-end" gap="sm">
      <Select size="xs" w={260} label="Open an illustrative project (no class)" value={ex} onChange={setEx} searchable
        data-testid="admin-grant-example" data={(examples.data ?? []).map((e) => ({ value: e.id, label: e.name }))} />
      <Textarea size="xs" w={300} label="Why" value={reason} autosize minRows={1}
        onChange={(e) => setReason(e.currentTarget.value)} data-testid="admin-grant-reason" />
      <Button size="xs" onClick={() => go.mutate()} loading={go.isPending} disabled={!ex || reason.trim().length < 3}
        data-testid="admin-grant-send">Grant</Button>
    </Group>
  );
}

function GrantsTable({ rows, error, made = false }: { userId: number; rows?: Grant[]; error: unknown; made?: boolean }) {
  const qc = useQueryClient();
  const withdraw = useMutation({
    mutationFn: (g: Grant) => del(`/grants/${g.id}`),
    onSuccess: () => { for (const k of ["admin-user-grants", "admin-user-grants-made"]) qc.invalidateQueries({ queryKey: [k] }); },
    onError: (e) => notifyError(e),
  });
  if (error) return <ErrorBox error={error} />;
  if (!rows) return null;
  if (!rows.length) return made ? <Text size="sm" c="dimmed">No grants made by this user.</Text>
    : <Text size="sm" c="dimmed">No grants. While a user is a student in an open class, or their
    account has illustrative projects closed, those are hidden from them; a class's teacher or an administrator can
    open one to them.</Text>;
  return (
    <Table striped withTableBorder fz="xs" data-testid={made ? "admin-user-grants-made" : "admin-user-grants"}>
      <Table.Thead><Table.Tr>{made && <Table.Th>Recipient</Table.Th>}<Table.Th>Illustrative project</Table.Th>
        <Table.Th>Why</Table.Th><Table.Th>Class</Table.Th><Table.Th>Status</Table.Th><Table.Th>Granted</Table.Th>
        <Table.Th>Withdrawn</Table.Th><Table.Th /></Table.Tr></Table.Thead>
      <Table.Tbody>
        {rows.map((g) => (
          <Table.Tr key={g.id}>
            {made && <Table.Td><Anchor component={Link} to={`/admin/users/${g.user_id}?tab=grants`} fz="xs">{g.user}</Anchor></Table.Td>}
            <Table.Td>{g.example}</Table.Td>
            <Table.Td>{g.reason}</Table.Td>
            <Table.Td>{g.class_id ? <Anchor component={Link} to={`/classes/${g.class_id}`} fz="xs">{g.class_title}</Anchor> : g.class_title || "-"}</Table.Td>
            <Table.Td><GrantStatus g={g} /></Table.Td>
            <Table.Td>{g.granted_by}, {formatDate(g.granted_at, true)}</Table.Td>
            <Table.Td>{g.withdrawn_at ? `${g.withdrawn_by}, ${formatDate(g.withdrawn_at, true)}` : "-"}</Table.Td>
            <Table.Td>{g.in_force && <Button size="compact-xs" variant="subtle" color="red" onClick={() => withdraw.mutate(g)}
              data-testid={`admin-withdraw-${g.id}`}>Withdraw</Button>}</Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  );
}

/** The grants this user made (a teacher, or an administrator): in force first, with Withdraw. */
function GrantsMadeTab({ userId }: { userId: number }) {
  const rows = useQuery({ queryKey: ["admin-user-grants-made", userId],
    queryFn: () => get<Grant[]>(`/admin/users/${userId}/grants-made`) });
  return <GrantsTable userId={userId} rows={rows.data} error={rows.error} made />;
}

/** The header's Groups line (G5): each group of the user with their roles there; a site admin, or that group's admin,
 * removes them from it or adds them to one of the groups they manage. */
function UserGroups({ u, full, manageable, onChange }: { u: AdminUser; full: boolean; manageable: Set<string>; onChange: () => void }) {
  const all = useQuery({ queryKey: ["admin-groups"], queryFn: () => get<GroupInfo[]>("/admin/groups"), enabled: full });
  const { data: me } = useMe();
  const [adding, setAdding] = useState<string | null>(null);
  const act = useMutation({
    mutationFn: ({ method, path, body }: { method: string; path: string; body?: unknown }) =>
      method === "DELETE" ? del(path) : post(path, body),
    onSuccess: () => { setAdding(null); onChange(); }, onError: (e) => notifyError(e),
  });
  const groups = u.groups ?? [];
  const can = (gid: string) => full || manageable.has(gid);
  const options = (full ? (all.data ?? []).map((g) => ({ id: g.id, name: g.name }))
    : adminGroups(me).map((g) => ({ id: g.id, name: g.name }))).filter((g) => !groups.some((x) => x.id === g.id));
  return (
    <Group mt="sm" gap="xs" align="center" data-testid="user-groups">
      <Text size="sm" c="dimmed">Groups</Text>
      {!groups.length && <Text size="sm" c="dimmed">none</Text>}
      {groups.map((g) => (
        <Badge key={g.id} size="lg" variant="light" color={g.status === "pending" ? "orange" : g.student_only ? "gray" : "indigo"}
          tt="none" data-testid={`user-group-${g.id}`}
          rightSection={can(g.id) && !(g.group_admin && !full) ? (
            <CloseButton size="xs" aria-label={`Remove from ${g.name}`} data-testid={`user-group-remove-${g.id}`}
              onClick={() => act.mutate({ method: "DELETE", path: `/groups/${g.id}/members/${u.id}` })} />) : undefined}>
          {g.name}: {roleWords(g).join(", ")}
        </Badge>))}
      {!!options.length && (
        <Group gap={4}>
          <Select size="xs" w={180} placeholder="Add to a group" value={adding} onChange={setAdding} data-testid="user-group-add"
            data={options.map((g) => ({ value: g.id, label: g.name }))} />
          <Button size="compact-sm" variant="light" disabled={!adding} loading={act.isPending} data-testid="user-group-add-go"
            onClick={() => adding && act.mutate({ method: "POST", path: `/groups/${adding}/members`, body: { who: u.email } })}>Add</Button>
        </Group>)}
    </Group>
  );
}
