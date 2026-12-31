// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> a user -> Projects: the projects the user owns and those shared with them. Open shows a project read-only
// (the view is in the audit log); Files lists a project's files; Delete removes a project the user owns, or one file,
// with a reason the owner is told (the project routes give admins read-only access, so clean-up is here). A project
// is not deleted while one of its jobs is queued or running (cancel it under the user's Jobs).
import { Anchor, Badge, Button, Group, Modal, Stack, Table, Text, TextInput, Textarea, UnstyledButton } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { notifyError, notifyOk } from "../../components/Errors";
import { formatBytes, formatDate, get, request, type ProjectDetail } from "../../lib/api";
import { displayProductName } from "../../lib/modules";

export type AdminProject = { id: string; name: string; product: string; updated_at: string; files: number; bytes: number;
  others: number; members?: number; relation: "owner" | "editor" | "viewer" | null; owner_name: string | null };
type Target = { kind: "project" | "file"; id: string; name: string };
type SortKey = "name" | "product" | "files" | "relation" | "others" | "updated_at";

const COLUMNS: { key: SortKey; label: string; title?: string }[] = [
  { key: "name", label: "Name" }, { key: "product", label: "Product" }, { key: "files", label: "Files" },
  { key: "relation", label: "Owner / shared" },
  { key: "others", label: "Shared with", title: "People besides the owner who are members of the project or invited to it" },
  { key: "updated_at", label: "Changed" },
];

export function UserProjects({ userId }: { userId: number }) {
  const qc = useQueryClient();
  const rows = useQuery({ queryKey: ["admin-user-projects", userId],
    queryFn: () => get<AdminProject[]>(`/admin/users/${userId}/projects`) });
  const [open, setOpen] = useState<string | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [reason, setReason] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "updated_at", desc: true });
  const files = useQuery({ queryKey: ["admin-project-files", open], enabled: !!open,
    queryFn: () => get<ProjectDetail>(`/projects/${open}`) });
  const remove = useMutation({
    mutationFn: (t: Target) => request("DELETE", `/admin/${t.kind === "project" ? "projects" : "files"}/${t.id}`, { reason }),
    onSuccess: (_r, t) => {
      notifyOk(`Deleted ${t.kind} “${t.name}”; the owner was told.`);
      setTarget(null); setReason("");
      if (t.kind === "project" && open === t.id) setOpen(null);
      qc.invalidateQueries({ queryKey: ["admin-user-projects", userId] });
      qc.invalidateQueries({ queryKey: ["admin-project-files"] });
    },
    onError: (e) => notifyError(e),
  });
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (rows.data ?? []).filter((p) => !q || p.name.toLowerCase().includes(q)
      || displayProductName(p.product).toLowerCase().includes(q) || (p.owner_name ?? "").toLowerCase().includes(q));
    const value = (p: AdminProject): string | number => sort.key === "product" ? displayProductName(p.product)
      : sort.key === "relation" ? (p.relation === "owner" ? "" : `${p.relation} ${p.owner_name ?? ""}`) : (p[sort.key] ?? "");
    return [...list].sort((a, b) => {
      const x = value(a), y = value(b);
      const c = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
      return sort.desc ? -c : c;
    });
  }, [rows.data, search, sort]);
  const by = (key: SortKey) => setSort((s) => ({ key, desc: s.key === key ? !s.desc : key === "updated_at" }));
  return (
    <Stack gap="xs" data-testid="admin-user-projects">
      <Group justify="space-between">
        <Text size="sm" c="dimmed">{rows.data ? `${shown.length} of ${rows.data.length} projects` : ""}</Text>
        <TextInput size="xs" w={240} placeholder="Search name, product, owner" value={search}
          onChange={(e) => setSearch(e.currentTarget.value)} data-testid="admin-projects-search" />
      </Group>
      {rows.data && rows.data.length === 0 && <Text size="sm" c="dimmed">No projects.</Text>}
      {!!rows.data?.length && (
        <Table striped withTableBorder fz="xs" data-testid="admin-projects-table">
          <Table.Thead><Table.Tr>
            {COLUMNS.map((c) => (
              <Table.Th key={c.key} title={c.title}>
                <UnstyledButton onClick={() => by(c.key)} data-testid={`sort-${c.key}`} fz="xs" fw={600}>
                  {c.label}{sort.key === c.key ? (sort.desc ? " ↓" : " ↑") : ""}
                </UnstyledButton>
              </Table.Th>
            ))}
            <Table.Th />
          </Table.Tr></Table.Thead>
          <Table.Tbody>
            {shown.map((p) => (
              <Table.Tr key={p.id} data-testid="admin-project-row">
                <Table.Td>{p.name}</Table.Td><Table.Td>{displayProductName(p.product)}</Table.Td>
                <Table.Td>{p.files} ({formatBytes(p.bytes)})</Table.Td>
                <Table.Td>{p.relation === "owner" ? <Badge size="xs" variant="light" color="gray">owner</Badge>
                  : <Text size="xs">{p.relation} in {p.owner_name ?? "someone"}'s</Text>}</Table.Td>
                <Table.Td>{p.others || "-"}</Table.Td>
                <Table.Td>{formatDate(p.updated_at)}</Table.Td>
                <Table.Td><Group gap={4} wrap="nowrap">
                  <Anchor component={Link} to={`/projects/${p.id}`} fz="xs" title="Read-only; the view is recorded in the audit log">Open</Anchor>
                  <Button size="compact-xs" variant="subtle" onClick={() => setOpen(open === p.id ? null : p.id)}>
                    {open === p.id ? "Hide files" : "Files"}</Button>
                  {p.relation === "owner" && (
                    <Button size="compact-xs" color="red" variant="light" data-testid={`admin-delete-project-${p.id}`}
                      onClick={() => setTarget({ kind: "project", id: p.id, name: p.name })}>Delete</Button>)}
                </Group></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {open && files.data && (
        <Table withTableBorder fz="xs" data-testid="admin-project-files">
          <Table.Tbody>
            {files.data.files.map((f) => (
              <Table.Tr key={f.id}>
                <Table.Td>{f.name}</Table.Td><Table.Td>{f.kind}</Table.Td><Table.Td>{formatBytes(f.size)}</Table.Td>
                <Table.Td><Button size="compact-xs" color="red" variant="subtle"
                  onClick={() => setTarget({ kind: "file", id: f.id, name: f.name })}>Delete</Button></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      <Modal opened={!!target} onClose={() => setTarget(null)} centered title={target ? `Delete ${target.kind} “${target.name}”` : ""}>
        <Stack gap="sm">
          <Text size="sm">{target?.kind === "project" ? "The project, all its files and its members' access go for good."
            : "The file goes for good."} The owner gets a notice with the reason; the audit log keeps it.</Text>
          <Textarea label="Reason (told to the owner)" value={reason} onChange={(e) => setReason(e.currentTarget.value)}
            maxLength={500} autosize minRows={2} data-testid="admin-delete-reason" />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setTarget(null)}>Keep it</Button>
            <Button color="red" loading={remove.isPending} onClick={() => target && remove.mutate(target)}
              data-testid="admin-delete-confirm">Delete</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
