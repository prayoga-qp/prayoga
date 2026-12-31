// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> Classes (classes A6): every class on the site with its counts, the storage its deletion frees (the
// snapshots' files; students' working copies stay theirs), created / closed, last activity; sortable and searchable.
// Per class: Open (read-only, audited), CSV / zip, Advanced resources, Delete (count-confirmed). For space after the
// grades are final: "closed more than N months ago" and "Download all, then delete" for the selected closed classes.
import { Alert, Anchor, Button, Checkbox, Group, Modal, MultiSelect, Progress, Select, Stack, Switch, Table, Text, TextInput, UnstyledButton } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { download, formatBytes, formatDate, get, patch, put, request } from "../../lib/api";
import { DeleteWithSubmissionsModal } from "../classes/ClassPage";
import { ClassStudyForm } from "../classes/Study";

export interface AdminClassRow {
  id: string;
  group_id?: string | null;    // the class's group (G3) and its name
  group?: string | null;
  role?: "teacher" | "ta";     // the admin user page's Classes tab: the user's role there
  can_advanced?: boolean;      // the viewer may switch Advanced resources (a group admin: when the ceiling allows; G8)
  title: string;
  term: string;
  status: "draft" | "open" | "closed";
  teacher: string;
  teacher_id: number;
  advanced: boolean;
  students: number;
  assignments: number;
  submissions: number;
  storage_bytes: number;
  created_at: string;
  closed_at: string | null;
  last_activity: string;
  coordinators?: { id: number; name: string }[];   // the study's coordinators (A7d)
  study_id?: string | null;     // the research study (0019): its study, the arm, the switch, the teacher's request
  study_arm?: string;
  study_on?: boolean;
  study_requested_at?: string | null;
}

type SortKey = "title" | "teacher" | "term" | "status" | "students" | "assignments" | "submissions" | "storage_bytes"
  | "created_at" | "closed_at" | "last_activity";

const STATUS_WORD: Record<string, string> = { draft: "Draft", open: "Open", closed: "Closed" };
const STATUS_COLOR: Record<string, string> = { open: "teal", draft: "dimmed", closed: "gray" };
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;
const safeName = (t: string) => t.replace(/[^A-Za-z0-9._-]+/g, "_");
export const zipOf = (r: AdminClassRow) => download(`/classes/${r.id}/submissions.zip`, `${safeName(r.title)}_submissions.zip`);

/** ``full``: a site admin; a group admin (G5) sees their groups' classes without the site admin's controls (bulk
 * delete, Advanced resources, Delete, the research study's switch). */
export function ClassesTab({ full = true }: { full?: boolean }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<string | null>("");
  const [months, setMonths] = useState<number | string>("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "created_at", desc: true });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [deleting, setDeleting] = useState<AdminClassRow | null>(null);
  const [bulk, setBulk] = useState(false);
  const qc = useQueryClient();
  const path = `/admin/classes?q=${encodeURIComponent(q)}&status=${status ?? ""}${months !== "" ? `&closed_months=${months}` : ""}`;
  const rows = useQuery({ queryKey: ["admin-classes", q, status, months], queryFn: () => get<AdminClassRow[]>(path) });
  const coords = useQuery({ queryKey: ["study-coordinators"], queryFn: () => get<{ id: number; name: string }[]>("/admin/study-coordinators") });
  const advanced = useMutation({
    mutationFn: (v: { id: string; on: boolean }) => patch(`/admin/classes/${v.id}`, { advanced: v.on }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-classes"] }), onError: (e) => notifyError(e),
  });
  const sorted = useMemo(() => {
    const out = [...(rows.data ?? [])];
    out.sort((a, b) => {
      const x = a[sort.key] ?? "", y = b[sort.key] ?? "";
      const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return sort.desc ? -c : c;
    });
    return out;
  }, [rows.data, sort]);
  const chosen = sorted.filter((r) => picked.has(r.id) && r.status === "closed");
  // a sort button for a header; several in one header cell are stacked (the table fits a laptop screen: 14 Dec stack test)
  const sb = (key: SortKey, label: string) => (
    <UnstyledButton onClick={() => setSort((s) => ({ key, desc: s.key === key ? !s.desc : false }))}
      data-testid={`sort-${key}`} style={{ display: "block" }}><Text size="xs" fw={600}>{label}{sort.key === key ? (sort.desc ? " ▼" : " ▲") : ""}</Text>
    </UnstyledButton>);
  const th = (...keys: [SortKey, string][]) => <Table.Th style={{ whiteSpace: "normal", verticalAlign: "bottom" }}>{keys.map(([k, l]) => <span key={k}>{sb(k, l)}</span>)}</Table.Th>;
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return (
    <Stack>
      <Group align="flex-end">
        <TextInput label="Search" placeholder="title, term or teacher" value={q} w={240} onChange={(e) => setQ(e.currentTarget.value)}
          data-testid="classes-search" />
        <Select label="Status" w={140} value={status} onChange={setStatus} allowDeselect={false}
          data={[{ value: "", label: "All" }, { value: "draft", label: "Draft" }, { value: "open", label: "Open" }, { value: "closed", label: "Closed" }]} />
        <NumberField label="Closed more than (months) ago" w={220} min={0} value={months} onChange={setMonths}
          placeholder="any" data-testid="classes-months" />
        {full && <Button color="red" variant="light" disabled={!chosen.length} onClick={() => setBulk(true)} data-testid="bulk-delete">
          Download all, then delete ({chosen.length})</Button>}
      </Group>
      <ErrorBox error={rows.error} />
      {/* no sideways scrolling at a laptop's width: the counts and the dates share a cell each, the words wrap, the row
          actions are stacked; the scroll container is only for narrow windows */}
      <Table.ScrollContainer minWidth={860}>
        <Table striped fz="xs" verticalSpacing={6} data-testid="admin-classes">
          <Table.Thead><Table.Tr><Table.Th />{th(["title", "Class"], ["teacher", "Teacher"], ["term", "Term"])}
            {th(["status", "Status"])}{th(["students", "Students"], ["assignments", "Assignments"], ["submissions", "Submissions"])}
            {th(["storage_bytes", "Storage"])}{th(["created_at", "Created"], ["closed_at", "Closed"], ["last_activity", "Last activity"])}
            <Table.Th style={{ verticalAlign: "bottom" }}>Advanced</Table.Th>
            <Table.Th style={{ whiteSpace: "normal", verticalAlign: "bottom" }}>Study coordinators</Table.Th>
            <Table.Th style={{ whiteSpace: "normal", verticalAlign: "bottom" }}>Research study</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {sorted.map((r) => (
              <Table.Tr key={r.id} data-testid={`class-row-${r.id}`} style={{ verticalAlign: "top" }}>
                <Table.Td><Checkbox size="xs" checked={picked.has(r.id)} disabled={!full || r.status !== "closed"} onChange={() => toggle(r.id)}
                  aria-label={`Select ${r.title}`} data-testid={`pick-${r.id}`} /></Table.Td>
                <Table.Td style={{ minWidth: 120 }}>
                  <Anchor component={Link} to={`/classes/${r.id}`} fz="xs" fw={600}>{r.title}</Anchor>
                  <Text size="xs"><Anchor component={Link} to={`/admin/users/${r.teacher_id}`} fz="xs">{r.teacher}</Anchor></Text>
                  {r.term && <Text size="xs" c="dimmed">{r.term}</Text>}
                </Table.Td>
                <Table.Td><Text size="xs" fw={600} c={STATUS_COLOR[r.status] ?? "dimmed"} data-testid={`status-${r.id}`}>
                  {STATUS_WORD[r.status] ?? r.status}</Text></Table.Td>
                <Table.Td style={{ whiteSpace: "nowrap" }}>
                  <Text size="xs">{plural(r.students, "student")}</Text>
                  <Text size="xs">{plural(r.assignments, "assignment")}</Text>
                  <Text size="xs">{plural(r.submissions, "submission")}</Text>
                </Table.Td>
                <Table.Td style={{ whiteSpace: "nowrap" }}>{formatBytes(r.storage_bytes)}</Table.Td>
                <Table.Td>
                  <Text size="xs">Created {formatDate(r.created_at)}</Text>
                  {r.closed_at && <Text size="xs">Closed {formatDate(r.closed_at)}</Text>}
                  <Text size="xs" c="dimmed">Last activity {formatDate(r.last_activity, true)}</Text>
                </Table.Td>
                <Table.Td><Switch size="xs" checked={r.advanced} aria-label="Advanced resources" data-testid={`advanced-${r.id}`} disabled={!full && !r.can_advanced}
                  onChange={(e) => advanced.mutate({ id: r.id, on: e.currentTarget.checked })} /></Table.Td>
                <Table.Td><Coordinators row={r} options={coords.data ?? []} /></Table.Td>
                <Table.Td style={{ minWidth: 110 }}><StudyCell row={r} full={full} /></Table.Td>
                <Table.Td><Stack gap={2} align="flex-start">
                  <Button size="compact-xs" variant="subtle" component={Link} to={`/classes/${r.id}`}>Open</Button>
                  <Button size="compact-xs" variant="subtle" onClick={() => download(`/classes/${r.id}/submissions.csv`,
                    `${safeName(r.title)}_submissions.csv`).catch(notifyError)}>CSV</Button>
                  <Button size="compact-xs" variant="subtle" onClick={() => zipOf(r).catch(notifyError)}>zip</Button>
                  {full && <Button size="compact-xs" variant="subtle" color="red" onClick={() => setDeleting(r)}
                    data-testid={`delete-${r.id}`}>Delete…</Button>}
                </Stack></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      <Text size="xs" c="dimmed">Open shows the class read-only; administrators' looks are in the audit log. Storage: the
        submitted snapshots' files, which deleting the class frees (students' working copies stay theirs). Advanced:
        the students' assignment copies run with the Advanced plan's resources per job.</Text>
      {deleting && <DeleteWithSubmissionsModal what="class" title={deleting.title} total={deleting.submissions}
        path={`/classes/${deleting.id}`} after="/admin" onClose={() => { setDeleting(null); qc.invalidateQueries({ queryKey: ["admin-classes"] }); }}
        onDownload={(fmt) => (fmt === "zip" ? zipOf(deleting) : download(`/classes/${deleting.id}/submissions.csv`,
          `${safeName(deleting.title)}_submissions.csv`)).catch(notifyError)} />}
      {bulk && <BulkDeleteModal rows={chosen} onClose={() => { setBulk(false); setPicked(new Set());
        qc.invalidateQueries({ queryKey: ["admin-classes"] }); }} />}
    </Stack>
  );
}

/** "Download all, then delete": for each chosen closed class, its zip, then its count-confirmed delete; a class whose
 *  download fails is not deleted. The storage freed is shown before confirming; the admin types the total number of
 *  submissions. */
export function BulkDeleteModal({ rows, onClose }: { rows: AdminClassRow[]; onClose: () => void }) {
  const total = rows.reduce((n, r) => n + r.submissions, 0);
  const freed = rows.reduce((n, r) => n + r.storage_bytes, 0);
  const [typed, setTyped] = useState<number | string>("");
  const [done, setDone] = useState<Record<string, "downloaded" | "deleted" | string>>({});
  const [running, setRunning] = useState(false);
  const run = async () => {
    setRunning(true);
    for (const r of rows) {
      try {
        await zipOf(r);
        setDone((d) => ({ ...d, [r.id]: "downloaded" }));
      } catch (e) {
        setDone((d) => ({ ...d, [r.id]: `download failed: ${e instanceof Error ? e.message : String(e)} - not deleted` }));
        continue;
      }
      try {
        await request("DELETE", `/classes/${r.id}`, r.submissions ? { submissions: r.submissions } : {});
        setDone((d) => ({ ...d, [r.id]: "deleted" }));
      } catch (e) {
        setDone((d) => ({ ...d, [r.id]: `delete failed: ${e instanceof Error ? e.message : String(e)}` }));
      }
    }
    setRunning(false);
    notifyOk("Finished: see each class's result.");
  };
  const finished = Object.keys(done).length === rows.length && !running;
  return (
    <Modal opened onClose={running ? () => undefined : onClose} title="Download all, then delete" centered size="lg">
      <Stack>
        <Alert color="red" p="xs" data-testid="bulk-summary"><Text size="sm">{rows.length} closed class{rows.length === 1 ? "" : "es"},{" "}
          <b>{total}</b> submission{total === 1 ? "" : "s"}, <b>{formatBytes(freed)}</b> freed. Each class's zip is
          downloaded first; a class is deleted only after its download. Students' working copies stay theirs.</Text></Alert>
        <Table fz="xs">
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={r.id}><Table.Td>{r.title}</Table.Td><Table.Td>{r.submissions} submissions</Table.Td>
                <Table.Td>{formatBytes(r.storage_bytes)}</Table.Td>
                <Table.Td data-testid={`bulk-state-${r.id}`}>{done[r.id] ?? (running ? "waiting" : "")}</Table.Td></Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        {running && <Progress value={(100 * Object.keys(done).length) / rows.length} />}
        {!finished && <NumberField label="Type the total number of submissions to confirm" value={typed} onChange={setTyped}
          min={0} data-testid="bulk-count" disabled={running} />}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={running}>{finished ? "Close" : "Cancel"}</Button>
          {!finished && <Button color="red" onClick={run} loading={running} disabled={Number(typed) !== total || typed === ""}
            data-testid="bulk-confirm">Download and delete</Button>}
        </Group>
      </Stack>
    </Modal>
  );
}

/** The class's research study: off / on with its arm (requested by the teacher), and the form to set it. */
function StudyCell({ row, full = true }: { row: AdminClassRow; full?: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  return (<>
    <Stack gap={2} align="flex-start">
      <Text size="xs" fw={row.study_on ? 600 : 400} c={row.study_on ? "teal" : undefined} data-testid={`study-${row.id}`}>
        {row.study_on ? `On, arm ${row.study_arm || "not set"}` : "Off"}</Text>
      {!row.study_on && row.study_requested_at && <Text size="xs" c="indigo">Requested by the teacher</Text>}
      {full && <Button size="compact-xs" variant="subtle" onClick={() => setOpen(true)} data-testid={`study-edit-${row.id}`}>Change study…</Button>}
    </Stack>
    {open && (
      <Modal opened onClose={() => setOpen(false)} title={`Research study: ${row.title}`} size="lg" centered>
        <ClassStudyForm classId={row.id} onSaved={() => qc.invalidateQueries({ queryKey: ["admin-classes"] })} />
        <Text size="xs" c="dimmed" mt="xs">Studies and their documents are under Study. Switching on needs the approval valid
          today, the information sheet, the approved wording, an arm and an independent coordinator.</Text>
      </Modal>
    )}
  </>);
}

/** The class's study coordinators (users with the permission), saved when the list changes. */
function Coordinators({ row, options }: { row: AdminClassRow; options: { id: number; name: string }[] }) {
  const qc = useQueryClient();
  const save = useMutation({ mutationFn: (ids: string[]) => put(`/admin/classes/${row.id}/coordinators`, { user_ids: ids.map(Number) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-classes"] }), onError: (e) => notifyError(e) });
  const value = (row.coordinators ?? []).map((c) => String(c.id));
  const data = [...options, ...(row.coordinators ?? []).filter((c) => !options.some((o) => o.id === c.id))]
    .map((o) => ({ value: String(o.id), label: o.name }));
  if (!options.length && !value.length) return <Text size="xs" c="dimmed">none (give the permission on a user page)</Text>;
  return <MultiSelect size="xs" w={160} data={data} value={value} onChange={(v) => save.mutate(v)} placeholder="none"
    aria-label={`Study coordinators of ${row.title}`} data-testid={`coordinators-${row.id}`} />;
}
