// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> Groups (G5). A site admin: every group (kind, e-mail domains, approval, members, pending, students, its
// admins), New group, Edit, and Open (the group page). A group admin: the groups they administer, each opening its
// group page (/admin/groups/<id>): members and roles, pending joins, the group's classes and studies.
import { Anchor, Badge, Button, Group, Modal, Select, Stack, Switch, Table, TagsInput, Text, TextInput } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { get, patch, post } from "../../lib/api";
import { GROUP_KINDS, type GroupInfo, type GroupListed } from "../../lib/groups";
import { useMe } from "../../lib/hooks";

export function GroupsTab() {
  const { data: me } = useMe();
  const full = me?.role === "admin";
  const all = useQuery({ queryKey: ["admin-groups"], queryFn: () => get<GroupInfo[]>("/admin/groups"), enabled: full });
  const listed = useQuery({ queryKey: ["groups"], queryFn: () => get<GroupListed[]>("/groups"), enabled: !full && !!me });
  const [editing, setEditing] = useState<GroupInfo | "new" | null>(null);
  const rows: GroupInfo[] = full ? all.data ?? [] : (listed.data ?? []).filter((g) => g.manage);
  return (
    <Stack>
      <Group justify="space-between">
        <Text size="sm" c="dimmed">{full
          ? "Institutes, labs and departments. Their group admins approve members and give Teacher and Study coordinator in the group."
          : "The groups you administer: open one for its members, joins, classes and studies."}</Text>
        {full && <Button size="xs" onClick={() => setEditing("new")} data-testid="group-new">New group</Button>}
      </Group>
      <ErrorBox error={all.error ?? listed.error} />
      {(all.data || listed.data) && !rows.length && <Text size="sm" c="dimmed">No groups yet.</Text>}
      {!!rows.length && (
        <Table striped fz="sm" verticalSpacing={6} data-testid="groups-table">
          <Table.Thead><Table.Tr><Table.Th>Group</Table.Th><Table.Th>Kind</Table.Th><Table.Th>E-mail domains</Table.Th>
            <Table.Th>Joining</Table.Th>{full && <Table.Th>Members</Table.Th>}{full && <Table.Th>Group admins</Table.Th>}
            <Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map((g) => (
              <Table.Tr key={g.id} data-testid={`group-row-${g.id}`} style={{ verticalAlign: "top" }}>
                <Table.Td><Anchor component={Link} to={`/admin/groups/${g.id}`} fw={600} size="sm">{g.name}</Anchor></Table.Td>
                <Table.Td>{GROUP_KINDS.find((k) => k.value === g.kind)?.label ?? g.kind}</Table.Td>
                <Table.Td>{g.email_domains.join(", ") || "-"}</Table.Td>
                <Table.Td>{g.approval_required ? "approved by a group admin" : "open"}</Table.Td>
                {full && <Table.Td>{g.members ?? 0}{g.pending ? <Badge size="xs" color="orange" ml={4}>{g.pending} waiting</Badge> : null}
                  {g.students ? <Text size="xs" c="dimmed">{g.students} student-only</Text> : null}</Table.Td>}
                {full && <Table.Td>{g.admins?.join(", ") || <Text span size="xs" c="orange">none yet</Text>}</Table.Td>}
                <Table.Td><Group gap={4} wrap="nowrap">
                  <Button size="compact-xs" variant="subtle" component={Link} to={`/admin/groups/${g.id}`}>Open</Button>
                  {full && <Button size="compact-xs" variant="subtle" onClick={() => setEditing(g)} data-testid={`group-edit-${g.id}`}>Edit…</Button>}
                </Group></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {editing && <GroupForm group={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </Stack>
  );
}

/** New group / Edit (site admins): name, kind, e-mail domains, whether joining needs a group admin's approval. */
export function GroupForm({ group, onClose }: { group: GroupInfo | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(group?.name ?? "");
  const [kind, setKind] = useState<string | null>(group?.kind ?? "institute");
  const [domains, setDomains] = useState<string[]>(group?.email_domains ?? []);
  const [approval, setApproval] = useState(group?.approval_required ?? true);
  const save = useMutation({
    mutationFn: () => {
      const body = { name: name.trim(), kind, email_domains: domains, approval_required: approval };
      return group ? patch<GroupInfo>(`/admin/groups/${group.id}`, body) : post<GroupInfo>("/admin/groups", body);
    },
    onSuccess: () => {
      notifyOk(group ? "Group saved." : "Group made: open it to add members and appoint its group admins.");
      qc.invalidateQueries({ queryKey: ["admin-groups"] }); qc.invalidateQueries({ queryKey: ["groups"] });
      if (group) qc.invalidateQueries({ queryKey: ["group", group.id] });
      onClose();
    },
    onError: (e) => notifyError(e),
  });
  return (
    <Modal opened onClose={onClose} title={group ? `Edit ${group.name}` : "New group"} centered>
      <Stack>
        <TextInput label="Name" value={name} onChange={(e) => setName(e.currentTarget.value)} data-testid="group-name" />
        <Select label="Kind" value={kind} onChange={setKind} allowDeselect={false} data={GROUP_KINDS} />
        <TagsInput label="E-mail domains" description="Accounts with these addresses join at their first login (e.g. iitb.ac.in)"
          value={domains} onChange={setDomains} data-testid="group-domains" />
        <Switch label="Joining needs a group admin's approval" checked={approval}
          onChange={(e) => setApproval(e.currentTarget.checked)} data-testid="group-approval" />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!name.trim()} data-testid="group-save">
            {group ? "Save" : "Make the group"}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
