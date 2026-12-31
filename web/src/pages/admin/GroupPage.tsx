// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A group's page (/admin/groups/<id>, G5), for its group admins and the site admins: the members waiting to join
// (Approve / Decline), the members with their roles (Teacher and Study coordinator; group admin - appointed by a site
// admin; student-only), Add, Remove; the group's classes and studies. A site admin also edits the group.
import { Anchor, Badge, Button, Card, Checkbox, Group, Stack, Switch, Table, Tabs, Text, TextInput } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { PageTitle } from "../../components/Layout";
import { PersonPicker } from "../../components/PersonPicker";
import { formatDate, get, request } from "../../lib/api";
import { GROUP_KINDS, type GroupListed, type GroupMemberInfo } from "../../lib/groups";
import { useMe } from "../../lib/hooks";
import { moduleOfProduct } from "../../lib/modules";
import { useSite } from "../../lib/site";
import { STUDY_STATE, type StudyInfo } from "../classes/Study";
import type { AdminClassRow } from "./ClassesTab";
import { GroupForm } from "./GroupsTab";

export function GroupPage() {
  const { id = "" } = useParams();
  const { data: me } = useMe();
  const site = useSite();
  const full = me?.role === "admin";
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "members";
  const groups = useQuery({ queryKey: ["groups"], queryFn: () => get<GroupListed[]>("/groups") });
  const g = groups.data?.find((x) => x.id === id);
  const [editing, setEditing] = useState(false);
  if (groups.error) return <ErrorBox error={groups.error} />;
  if (groups.data && (!g || !g.manage)) return <Text>Group not found.</Text>;
  if (!g) return null;
  return (
    <Stack>
      <PageTitle title={g.name}>
        <Badge size="lg" variant="light" color="gray">{GROUP_KINDS.find((k) => k.value === g.kind)?.label ?? g.kind}</Badge>
        <Button variant="default" component={Link} to="/admin?tab=groups">All groups</Button>
        {full && <Button variant="default" onClick={() => setEditing(true)} data-testid="group-page-edit">Edit…</Button>}
      </PageTitle>
      <Text size="sm" c="dimmed">E-mail domains: {g.email_domains.join(", ") || "none"} · joining {g.approval_required
        ? "needs a group admin's approval" : "is open"}.</Text>
      <Tabs value={tab} onChange={(t) => setParams(t && t !== "members" ? { tab: t } : {}, { replace: true })} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="members">Members</Tabs.Tab>
          {site.classes && <Tabs.Tab value="classes">Classes</Tabs.Tab>}
          {site.classes && <Tabs.Tab value="studies">Studies</Tabs.Tab>}
          <Tabs.Tab value="plans">Plans</Tabs.Tab>
          {site.type === "edu" && <Tabs.Tab value="examples">Illustrative projects</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="members" pt="md"><Members groupId={g.id} full={full} classes={site.classes} /></Tabs.Panel>
        <Tabs.Panel value="classes" pt="md"><GroupClasses groupId={g.id} /></Tabs.Panel>
        <Tabs.Panel value="studies" pt="md"><GroupStudies groupId={g.id} /></Tabs.Panel>
        <Tabs.Panel value="examples" pt="md"><GroupExamples groupId={g.id} /></Tabs.Panel>
        <Tabs.Panel value="plans" pt="md"><GroupPlans groupId={g.id} full={full} /></Tabs.Panel>
      </Tabs>
      {editing && <GroupForm group={g} onClose={() => setEditing(false)} />}
    </Stack>
  );
}

function Members({ groupId, full, classes }: { groupId: string; full: boolean; classes: boolean }) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const q = useQuery({ queryKey: ["group", groupId, "members"], queryFn: () => get<GroupMemberInfo[]>(`/groups/${groupId}/members`) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["group", groupId] }); qc.invalidateQueries({ queryKey: ["groups"] });
    qc.invalidateQueries({ queryKey: ["admin-groups"] }); qc.invalidateQueries({ queryKey: ["me"] }); };
  const act = useMutation({
    mutationFn: ({ method, path, body }: { method: string; path: string; body?: unknown }) => request(method, path, body),
    onSuccess: () => refresh(), onError: (e) => notifyError(e),
  });
  const [who, setWho] = useState("");
  const [studentOnly, setStudentOnly] = useState(false);
  const [addKey, setAddKey] = useState(0);                  // a new picker after each add: the box starts empty
  const add = useMutation({
    mutationFn: () => request("POST", `/groups/${groupId}/members`, { who: who.trim(), student_only: studentOnly }),
    onSuccess: () => { notifyOk("Added."); setWho(""); setStudentOnly(false); setAddKey((n) => n + 1); refresh(); },
    onError: (e) => notifyError(e),
  });
  const rows = q.data ?? [];
  const pending = rows.filter((m) => m.status === "pending");
  const active = rows.filter((m) => m.status === "active");
  const url = (m: GroupMemberInfo) => `/groups/${groupId}/members/${m.user_id}`;
  const role = (m: GroupMemberInfo, field: "teacher" | "study_coordinator" | "group_admin", label: string, disabled = false) => (
    <Switch size="xs" label={label} checked={m[field]} disabled={disabled || act.isPending} data-testid={`${field}-${m.user_id}`}
      onChange={(e) => act.mutate({ method: "PATCH", path: url(m), body: { [field]: e.currentTarget.checked } })} />);
  return (
    <Stack>
      <ErrorBox error={q.error} />
      {!!pending.length && (
        <Card withBorder data-testid="group-pending">
          <Text fw={600} size="sm" mb="xs">Waiting to join ({pending.length})</Text>
          <Table fz="sm"><Table.Tbody>
            {pending.map((m) => (
              <Table.Tr key={m.user_id}>
                <Table.Td><Text size="sm">{m.name}</Text><Text size="xs" c="dimmed">{m.email}</Text></Table.Td>
                <Table.Td><Text size="xs" c="dimmed">{m.joined_by === "domain" ? "by e-mail domain" : "asked"} · {formatDate(m.created_at, true)}</Text>
                  {m.account_pending && <Text size="xs" c="orange" data-testid={`group-account-pending-${m.user_id}`}>
                    New account: approving lets them in (no site admin needed)</Text>}</Table.Td>
                <Table.Td><Group gap={4} justify="flex-end">
                  <Button size="compact-xs" color="teal" onClick={() => act.mutate({ method: "POST", path: `${url(m)}/approve` })}
                    data-testid={`group-approve-${m.user_id}`}>Approve</Button>
                  <Button size="compact-xs" variant="light" color="red" onClick={() => act.mutate({ method: "POST", path: `${url(m)}/decline` })}
                    data-testid={`group-decline-${m.user_id}`}>Decline</Button>
                </Group></Table.Td>
              </Table.Tr>))}
          </Table.Tbody></Table>
        </Card>
      )}
      <Card withBorder>
        <Text fw={600} size="sm" mb="xs">Members ({active.length})</Text>
        <Table fz="sm" verticalSpacing={6} data-testid="group-members">
          <Table.Thead><Table.Tr><Table.Th>Person</Table.Th><Table.Th>Membership</Table.Th><Table.Th>Roles in the group</Table.Th>
            <Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {active.map((m) => (
              <Table.Tr key={m.user_id} data-testid={`group-member-${m.user_id}`} style={{ verticalAlign: "top" }}>
                <Table.Td><Anchor component={Link} to={`/admin/users/${m.user_id}`} size="sm">{m.name}</Anchor>
                  <Text size="xs" c="dimmed">{m.email}</Text></Table.Td>
                <Table.Td><Text size="xs">{m.student_only ? "student-only (joined through a class)" : "member"}</Text>
                  <Text size="xs" c="dimmed">{({ upgrade: "from the upgrade", request: "asked", domain: "by e-mail domain",
                    class: "through a class", admin: "added" } as Record<string, string>)[m.joined_by] ?? m.joined_by}</Text></Table.Td>
                <Table.Td><Stack gap={4}>
                  {classes && role(m, "teacher", "Teacher (makes classes)")}
                  {classes && role(m, "study_coordinator", "Study coordinator")}
                  {role(m, "group_admin", "Group admin", !full)}
                  {m.student_only && <Text size="xs" c="dimmed">A role makes them a full member.</Text>}
                </Stack></Table.Td>
                <Table.Td><Stack gap={2} align="flex-end">
                  {!m.student_only && !m.group_admin && !m.teacher && !m.study_coordinator && (
                    <Button size="compact-xs" variant="subtle" onClick={() => act.mutate({ method: "PATCH", path: url(m), body: { student_only: true } })}
                      data-testid={`student-only-${m.user_id}`}>Make student-only</Button>)}
                  {m.student_only && <Button size="compact-xs" variant="subtle" onClick={() => act.mutate({ method: "PATCH", path: url(m), body: { student_only: false } })}
                    data-testid={`full-${m.user_id}`}>Make a full member</Button>}
                  {(full || !m.group_admin) && m.user_id !== me?.id && (
                    <Button size="compact-xs" variant="subtle" color="red" onClick={() => act.mutate({ method: "DELETE", path: url(m) })}
                      data-testid={`group-remove-${m.user_id}`}>Remove</Button>)}
                </Stack></Table.Td>
              </Table.Tr>))}
          </Table.Tbody>
        </Table>
        <Group mt="sm" align="flex-end">
          <PersonPicker key={addKey} url={`/groups/${groupId}/candidates`} label="Add someone" onPick={setWho} testId="group-add-who" />
          <Checkbox size="xs" label="as a student-only member" checked={studentOnly} onChange={(e) => setStudentOnly(e.currentTarget.checked)} />
          <Button size="xs" disabled={!who.trim()} loading={add.isPending} onClick={() => add.mutate()} data-testid="group-add">Add</Button>
        </Group>
        {!full && <Text size="xs" c="dimmed" mt="xs">Group admins are appointed by a site admin. Removing someone keeps their
          projects, classes and submissions.</Text>}
      </Card>
    </Stack>
  );
}

function GroupClasses({ groupId }: { groupId: string }) {
  const q = useQuery({ queryKey: ["group", groupId, "classes"], queryFn: () => get<AdminClassRow[]>(`/admin/classes?group_id=${groupId}`) });
  return <ClassTable rows={q.data} error={q.error} testId="group-classes" />;
}

/** Classes as the group page and the admin user page show them: class, (role), group, status, students, assignments,
 * last activity, Open. */
export function ClassTable({ rows, error, testId, roles = false }: { rows?: AdminClassRow[]; error: unknown; testId: string; roles?: boolean }) {
  if (error) return <ErrorBox error={error} />;
  if (rows && !rows.length) return <Text size="sm" c="dimmed">No classes.</Text>;
  return (
    <Table striped fz="sm" verticalSpacing={6} data-testid={testId}>
      <Table.Thead><Table.Tr><Table.Th>Class</Table.Th>{roles && <Table.Th>Role</Table.Th>}<Table.Th>Group</Table.Th>
        <Table.Th>Status</Table.Th><Table.Th>Students</Table.Th><Table.Th>Assignments</Table.Th><Table.Th>Last activity</Table.Th>
        <Table.Th /></Table.Tr></Table.Thead>
      <Table.Tbody>
        {(rows ?? []).map((k) => (
          <Table.Tr key={k.id} data-testid={`${testId}-${k.id}`}>
            <Table.Td><Text size="sm" fw={600}>{k.title}</Text><Text size="xs" c="dimmed">{[k.teacher, k.term].filter(Boolean).join(" · ")}</Text></Table.Td>
            {roles && <Table.Td>{k.role === "ta" ? "TA" : "Teacher"}</Table.Td>}
            <Table.Td>{k.group ?? "-"}</Table.Td>
            <Table.Td>{{ draft: "Draft", open: "Open", closed: "Closed" }[k.status] ?? k.status}</Table.Td>
            <Table.Td>{k.students}</Table.Td>
            <Table.Td>{k.assignments}</Table.Td>
            <Table.Td><Text size="xs">{formatDate(k.last_activity, true)}</Text></Table.Td>
            <Table.Td><Button size="compact-xs" variant="subtle" component={Link} to={`/classes/${k.id}`}>Open</Button></Table.Td>
          </Table.Tr>))}
      </Table.Tbody>
    </Table>
  );
}

function GroupStudies({ groupId }: { groupId: string }) {
  const q = useQuery({ queryKey: ["studies"], queryFn: () => get<StudyInfo[]>("/study/studies") });
  return <StudyTable rows={q.data?.filter((s) => s.group_id === groupId)} error={q.error} testId="group-studies" />;
}

/** Studies as the group page and the admin user page show them: study, group, classes, approval, consents, Open. */
export function StudyTable({ rows, error, testId }: { rows?: StudyInfo[]; error: unknown; testId: string }) {
  if (error) return <ErrorBox error={error} />;
  if (rows && !rows.length) return <Text size="sm" c="dimmed">No studies.</Text>;
  return (
    <Table striped fz="sm" verticalSpacing={6} data-testid={testId}>
      <Table.Thead><Table.Tr><Table.Th>Study</Table.Th><Table.Th>Group</Table.Th><Table.Th>Classes (arm)</Table.Th>
        <Table.Th>Approval</Table.Th><Table.Th>Consents</Table.Th><Table.Th /></Table.Tr></Table.Thead>
      <Table.Tbody>
        {(rows ?? []).map((st) => (
          <Table.Tr key={st.id} data-testid={`${testId}-${st.id}`} style={{ verticalAlign: "top" }}>
            <Table.Td><Text size="sm" fw={600}>{st.title}</Text></Table.Td>
            <Table.Td>{st.group ?? "-"}</Table.Td>
            <Table.Td><Text size="xs">{st.classes.map((c) => `${c.title} (${c.arm || "no arm"}${c.on ? ", on" : ""})`).join("; ") || "-"}</Text></Table.Td>
            <Table.Td><Text size="xs" fw={600} c={STUDY_STATE[st.status].color}>{STUDY_STATE[st.status].label}</Text>
              {st.approval && <Text size="xs" c="dimmed">{st.approval.valid_from} to {st.approval.valid_until}</Text>}</Table.Td>
            <Table.Td><Text size="xs">{st.consents.given} given, {st.consents.withdrawn} withdrawn</Text></Table.Td>
            <Table.Td><Button size="compact-xs" variant="subtle" component={Link} to={`/study/s/${st.id}`}>Open</Button></Table.Td>
          </Table.Tr>))}
      </Table.Tbody>
    </Table>
  );
}

type GroupExample = { id: string; name: string; product: string; allowed: boolean };

/** An education site (G7): the illustrative projects open to the group's members (and the only ones its teachers
 * grant). Ticked ones are saved together; the change is logged. */
function GroupExamples({ groupId }: { groupId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["group", groupId, "examples"], queryFn: () => get<GroupExample[]>(`/groups/${groupId}/examples`) });
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const current = picked ?? new Set((q.data ?? []).filter((e) => e.allowed).map((e) => e.id));
  const save = useMutation({
    mutationFn: () => request("PUT", `/groups/${groupId}/examples`, { allowed: [...current].sort() }),
    onSuccess: (rows) => { qc.setQueryData(["group", groupId, "examples"], rows); setPicked(null); notifyOk("Saved."); },
    onError: (e) => notifyError(e),
  });
  const dirty = picked !== null;
  const toggle = (id: string) => setPicked(() => { const n = new Set(current); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  if (q.error) return <ErrorBox error={q.error} />;
  return (
    <Card withBorder>
      <Text size="sm" c="dimmed" mb="xs">On this education site, illustrative projects are closed to everyone. The ones ticked
        here are open to the group's members (not to students while they are in an open class), and they are the only
        ones the group's teachers can grant.</Text>
      <Stack gap={4} data-testid="group-examples">
        {(q.data ?? []).map((e) => (
          <Checkbox key={e.id} size="sm" label={<>{e.name} <Text span size="xs" c="dimmed">({moduleOfProduct(e.product)?.name ?? e.product})</Text></>}
            checked={current.has(e.id)} onChange={() => toggle(e.id)} data-testid={`group-example-${e.id}`} />))}
        {q.data && !q.data.length && <Text size="sm" c="dimmed">No illustrative projects on this site.</Text>}
      </Stack>
      <Group mt="sm"><Button size="xs" disabled={!dirty} loading={save.isPending} onClick={() => save.mutate()}
        data-testid="group-examples-save">Save</Button>{dirty && <Text size="xs" c="orange">Not saved yet.</Text>}</Group>
    </Card>
  );
}

type PlanRow = { key: string; label: string; unit: string; site: number; group: number | null; cap: number };
interface GroupPlansView {
  plans: Record<string, { name: string; limits: PlanRow[] }>;
  ceiling: { limits: Record<string, number>; pool: Record<string, number>; advanced_classes: boolean };
  pool: { caps: Record<string, number>; usage: Record<string, number> };
}
const POOL_LABELS: [string, string, string][] = [["cpu_hours_month", "CPU-hours this month", "CPU-h"],
  ["storage_mb", "Storage", "MB"], ["jobs_per_day", "Jobs today", ""]];
const num = (v: string) => (v.trim() === "" ? null : Number(v));

/** Plans per group (G8): the group's values of Base and Advanced for its members (blank: the site's), each at most
 * the cap; the cap per limit (a site admin edits it here, read-only for group admins; a value above it offers
 * "Raise the cap to N too" in the same save - Sundeep, 18 Dec); the pool (shared by the group) with its usage; a
 * site admin also sets the pool's caps and the Advanced switch. */
function GroupPlans({ groupId, full }: { groupId: string; full: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["group", groupId, "plans"], queryFn: () => get<GroupPlansView>(`/groups/${groupId}/plans`) });
  const [vals, setVals] = useState<Record<string, Record<string, string>> | null>(null);
  const [caps, setCaps] = useState<Record<string, string> | null>(null);
  const [raise, setRaise] = useState<Record<string, number> | null>(null);       // the "Raise the cap too" question
  const [ceil, setCeil] = useState<{ pool: Record<string, string>; adv: boolean } | null>(null);
  const v = q.data;
  const current = vals ?? Object.fromEntries(Object.entries(v?.plans ?? {}).map(([k, p]) =>
    [k, Object.fromEntries(p.limits.map((r) => [r.key, r.group == null ? "" : String(r.group)]))]));
  const curCaps = caps ?? Object.fromEntries(Object.entries(v?.ceiling.limits ?? {}).map(([k, x]) => [k, String(x)]));
  const curCeil = ceil ?? { pool: Object.fromEntries(Object.entries(v?.ceiling.pool ?? {}).map(([k, x]) => [k, String(x)])),
    adv: !!v?.ceiling.advanced_classes };
  const done = (r: unknown) => { qc.setQueryData(["group", groupId, "plans"], r); setVals(null); setCaps(null); setCeil(null);
    setRaise(null); notifyOk("Saved."); };
  const save = useMutation({
    mutationFn: (raised: Record<string, number>) => {
      const body: Record<string, unknown> = { plans: Object.fromEntries(Object.entries(current).map(([k, row]) =>
        [k, Object.fromEntries(Object.entries(row).map(([key, x]) => [key, num(x)]))])) };
      if (full && (caps || Object.keys(raised).length)) {
        body.caps = { ...Object.fromEntries(Object.entries(curCaps).map(([k, x]) => [k, num(x)])), ...raised };
      }
      return request("PUT", `/groups/${groupId}/plans`, body);
    },
    onSuccess: done, onError: (e) => notifyError(e) });
  const saveCeil = useMutation({
    mutationFn: async () => {
      await request("PATCH", `/admin/groups/${groupId}`, { plan_ceiling: { limits: v?.ceiling.limits ?? {},
        pool: Object.fromEntries(Object.entries(curCeil.pool).map(([k, x]) => [k, num(x)])), advanced_classes: curCeil.adv } });
      return get(`/groups/${groupId}/plans`);
    },
    onSuccess: done, onError: (e) => notifyError(e) });
  if (q.error) return <ErrorBox error={q.error} />;
  if (!v) return null;
  const rows = Object.values(v.plans)[0]?.limits ?? [];
  const setVal = (plan: string, key: string, x: string) => setVals({ ...current, [plan]: { ...current[plan], [key]: x } });
  /** The cap with the edits: the cap entered (blank: none), never below the site plan's own value. */
  const capOf = (row: PlanRow, key: string) => {
    const c = num(curCaps[key] ?? "");
    return c == null || Number.isNaN(c) ? row.site : Math.max(c, row.site);
  };
  const above = () => {                                     // the caps a site admin's values need: key -> value
    const out: Record<string, number> = {};
    for (const [k, p] of Object.entries(v.plans)) {
      for (const row of p.limits) {
        const x = num(current[k]?.[row.key] ?? "");
        if (x != null && !Number.isNaN(x) && x > capOf(row, row.key)) out[row.key] = Math.max(out[row.key] ?? 0, x);
      }
    }
    return out;
  };
  const onSave = () => {
    const need = full ? above() : {};
    if (Object.keys(need).length) setRaise(need);
    else save.mutate({});
  };
  const labelOf = (key: string) => rows.find((r) => r.key === key)?.label ?? key;
  return (
    <Stack>
      <Card withBorder>
        <Text size="sm" c="dimmed" mb="xs">The values of the site's plans for the group's members: blank keeps the site's.
          A group can lower them, and raise them up to the cap{full ? "" : ", which a site admin sets"} (blank cap: the
          site plan's own value). A member of several groups gets the most generous; a site admin's limits for one
          person win.</Text>
        <Table fz="sm" data-testid="group-plans">
          <Table.Thead><Table.Tr><Table.Th>Limit</Table.Th>{Object.entries(v.plans).map(([k, p]) => (
            <Table.Th key={k}>{p.name}</Table.Th>))}<Table.Th>Cap</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={r.key}>
                <Table.Td>{r.label}{r.unit ? ` (${r.unit})` : ""}</Table.Td>
                {Object.entries(v.plans).map(([k, p]) => {
                  const row = p.limits.find((x) => x.key === r.key)!;
                  return (
                    <Table.Td key={k}>
                      <Group gap={6} wrap="nowrap">
                        <TextInput size="xs" w={90} placeholder={String(row.site)} value={current[k]?.[r.key] ?? ""}
                          onChange={(e) => setVal(k, r.key, e.currentTarget.value)} data-testid={`plan-${k}-${r.key}`} />
                        <Text size="xs" c="dimmed">site {row.site} · cap {capOf(row, r.key)}</Text>
                      </Group>
                    </Table.Td>);
                })}
                <Table.Td>{full
                  ? <TextInput size="xs" w={90} placeholder="site's" value={curCaps[r.key] ?? ""}
                      onChange={(e) => setCaps({ ...curCaps, [r.key]: e.currentTarget.value })} data-testid={`cap-${r.key}`} />
                  : <Text size="sm" data-testid={`cap-${r.key}`}>{v.ceiling.limits[r.key] ?? "site's"}</Text>}</Table.Td>
              </Table.Tr>))}
          </Table.Tbody>
        </Table>
        {raise && (
          <Card withBorder mt="sm" bg="var(--mantine-color-yellow-light)" data-testid="raise-cap">
            <Text size="sm" mb="xs">{Object.entries(raise).map(([k, x]) => `${labelOf(k)}: ${x} is above the cap`).join("; ")}.</Text>
            <Group gap="xs">
              <Button size="xs" onClick={() => save.mutate(raise)} loading={save.isPending} data-testid="raise-cap-save">
                {Object.entries(raise).length === 1 ? `Raise the cap to ${Object.values(raise)[0]} too`
                  : `Raise the caps too (${Object.entries(raise).map(([k, x]) => `${labelOf(k)} ${x}`).join(", ")})`}</Button>
              <Button size="xs" variant="default" onClick={() => setRaise(null)}>Cancel</Button>
            </Group>
          </Card>)}
        <Group mt="sm"><Button size="xs" disabled={!vals && !caps} loading={save.isPending && !raise} onClick={onSave}
          data-testid="group-plans-save">Save</Button>{(vals || caps) && <Text size="xs" c="orange">Not saved yet.</Text>}</Group>
      </Card>
      <Card withBorder data-testid="group-pool">
        <Text fw={600} size="sm" mb={4}>The group's pool</Text>
        <Text size="xs" c="dimmed" mb="xs">Shared by the members whose limits come from this group, and the work in its
          classes' assignment copies.</Text>
        {POOL_LABELS.map(([k, label, unit]) => (
          <Text size="sm" key={k} data-testid={`pool-${k}`}>{label}: {v.pool.usage[k] ?? 0}{unit ? ` ${unit}` : ""}
            {v.pool.caps[k] != null ? ` of ${v.pool.caps[k]}` : " (no cap)"}</Text>))}
      </Card>
      {full && (
        <Card withBorder data-testid="group-ceiling">
          <Text fw={600} size="sm" mb={4}>The pool's caps and Advanced classes (site admins)</Text>
          <Text size="xs" c="dimmed" mb="xs">The pool's caps (blank: none), and whether the group's admins may give its
            classes Advanced resources. The caps of single limits are in the table above.</Text>
          <Group align="flex-end" gap="sm">
            {POOL_LABELS.map(([k, label, unit]) => <TextInput key={k} size="xs" w={150} label={`Pool: ${label}${unit ? ` (${unit})` : ""}`}
              value={curCeil.pool[k] ?? ""} onChange={(e) => setCeil({ ...curCeil, pool: { ...curCeil.pool, [k]: e.currentTarget.value } })}
              data-testid={`ceiling-pool-${k}`} />)}
          </Group>
          <Switch mt="sm" size="sm" label="Its admins may give its classes Advanced resources" checked={curCeil.adv}
            onChange={(e) => setCeil({ ...curCeil, adv: e.currentTarget.checked })} data-testid="ceiling-advanced" />
          <Group mt="sm"><Button size="xs" disabled={!ceil} loading={saveCeil.isPending} onClick={() => saveCeil.mutate()}
            data-testid="ceiling-save">Save</Button></Group>
        </Card>
      )}
    </Stack>
  );
}
