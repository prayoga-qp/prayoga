// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Sharing a project (collaboration C4): the share dialog (members, invite, roles, remove, hand over, leave), the
// invitations waiting for the user, the view-only note, and the notice when someone else saved the set-up first.
import { Alert, Badge, Button, Card, Group, Modal, Select, Stack, Table, Text, TextInput } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { del, formatDate, get, patch, post, type Invitation, type Member, type ProjectDetail } from "../lib/api";
import { useMe } from "../lib/hooks";
import { displayProductName } from "../lib/modules";
import { accessOf, type SettingsConflict } from "../lib/projectAccess";
import { ErrorBox, notifyError, notifyOk } from "./Errors";

const ROLE_HELP: Record<string, string> = {
  editor: "Editor: changes the set-up, uploads files and runs calculations",
  viewer: "Viewer: sees and downloads everything, changes nothing",
};

export function RoleBadge({ role }: { role?: string | null }) {
  if (!role) return null;
  return <Badge size="sm" variant="light" color={role === "owner" ? "gray" : role === "editor" ? "teal" : "blue"}
    data-testid="role-badge">{role}</Badge>;
}

/** The set-up was saved by someone else since this page was loaded: nothing more is saved from here until it is
 * reloaded (the change and the reload are the user's to choose). */
export function showSettingsConflict(c: SettingsConflict) {
  notifications.show({
    id: "settings-conflict", color: "orange", autoClose: false, title: "The set-up was changed by someone else",
    message: (
      <Stack gap={6}>
        <Text size="sm">{c.message}</Text>
        <Text size="xs" c="dimmed">Your changes on this page are not saved from now on.</Text>
        <Group><Button size="xs" onClick={() => window.location.reload()} data-testid="settings-conflict-reload">Reload</Button></Group>
      </Stack>
    ),
  });
}

/** For a member who may not change the project. */
export function ViewOnlyNote({ project }: { project: ProjectDetail }) {
  const a = accessOf(project);
  if (a.can("run") || a.role === undefined || project.submission) return null;   // a snapshot has its own header
  return (
    <Alert color="blue" data-testid="view-only-note"
      title={a.role === "viewer" ? "You can view this project" : "Read-only (administrator's view)"}>
      {a.role === "viewer"
        ? "You see its set-up, files and results and can download them; changing it and running calculations is for its owner and editors. Ask the owner if you need more."
        : "Administrators see users' projects read-only; clean-up is under Admin → Users."}
    </Alert>
  );
}

/** Invitations to other users' projects, with Accept / Decline (on the projects page). */
export function InvitationsCard() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["invitations"], queryFn: () => get<Invitation[]>("/me/invitations") });
  const answer = useMutation({
    mutationFn: ({ id, yes }: { id: string; yes: boolean }) => post(`/me/invitations/${id}/${yes ? "accept" : "decline"}`, {}),
    onSuccess: (_r, v) => {
      qc.invalidateQueries({ queryKey: ["invitations"] });
      qc.invalidateQueries({ queryKey: ["projects"] });
      if (v.yes) nav(`/projects/${v.id}`); else notifyOk("Invitation declined.");
    },
    onError: (e) => notifyError(e),
  });
  if (!q.data?.length) return null;
  return (
    <Card withBorder mb="md" data-testid="invitations">
      <Text fw={600} mb="xs">Invitations</Text>
      <Stack gap="xs">
        {q.data.map((i) => (
          <Group key={i.project_id} justify="space-between" wrap="nowrap">
            <Text size="sm">{i.invited_by ?? "Someone"} invited you to <b>{i.project}</b> ({displayProductName(i.product)}) as {i.role}
              <Text span size="xs" c="dimmed"> · {formatDate(i.created_at)}</Text></Text>
            <Group gap="xs" wrap="nowrap">
              <Button size="xs" variant="default" onClick={() => answer.mutate({ id: i.project_id, yes: false })}>Decline</Button>
              {i.hidden
                ? <Text size="xs" c="dimmed" data-testid={`hidden-${i.project_id}`}>{i.hidden_reason || "hidden for now"}</Text>
                : <Button size="xs" onClick={() => answer.mutate({ id: i.project_id, yes: true })}
                    data-testid={`accept-${i.project_id}`}>Accept</Button>}
            </Group>
          </Group>
        ))}
      </Stack>
    </Card>
  );
}

/** The project's members. The owner invites, changes roles, removes and hands the project over; a member can leave. */
export function ShareDialog({ project, opened, onClose }: { project: ProjectDetail; opened: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const owner = accessOf(project).can("manage_members");
  const key = ["members", project.id];
  const members = useQuery({ queryKey: key, queryFn: () => get<Member[]>(`/projects/${project.id}/members`), enabled: opened });
  const [who, setWho] = useState("");
  const [role, setRole] = useState<string>("viewer");
  const [handing, setHanding] = useState<Member | null>(null);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ queryKey: ["project", project.id] });
    qc.invalidateQueries({ queryKey: ["projects"] });
  };
  const invite = useMutation({
    mutationFn: () => post<Member>(`/projects/${project.id}/members`, { who: who.trim(), role }),
    onSuccess: (m) => { notifyOk(`${m.name} is invited as ${m.role}.`); setWho(""); refresh(); },
  });
  const change = useMutation({
    mutationFn: ({ m, to }: { m: Member; to: string }) => patch(`/projects/${project.id}/members/${m.user_id}`, { role: to }),
    onSuccess: refresh, onError: (e) => notifyError(e),
  });
  const remove = useMutation({
    mutationFn: (m: Member) => del(`/projects/${project.id}/members/${m.user_id}`),
    onSuccess: refresh, onError: (e) => notifyError(e),
  });
  const hand = useMutation({
    mutationFn: (m: Member) => post(`/projects/${project.id}/transfer`, { user_id: m.user_id }),
    onSuccess: () => { notifyOk("The project is handed over; you are an editor now."); setHanding(null); refresh(); },
    onError: (e) => notifyError(e),
  });
  const leave = useMutation({
    mutationFn: (meId: number) => del(`/projects/${project.id}/members/${meId}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["projects"] }); onClose(); nav("/projects"); },
    onError: (e) => notifyError(e),
  });
  const { data: account } = useMe();
  const me = owner ? undefined : members.data?.find((m) => m.user_id === account?.id && m.status === "active");
  return (
    <Modal opened={opened} onClose={onClose} title={`Share “${project.name}”`} size="lg" centered>
      <Stack gap="sm">
        <ErrorBox error={members.error} />
        <Table fz="sm" data-testid="members">
          <Table.Tbody>
            {(members.data ?? []).map((m) => (
              <Table.Tr key={m.user_id}>
                <Table.Td>{m.name}{m.email && <Text span size="xs" c="dimmed"> · {m.email}</Text>}</Table.Td>
                <Table.Td>
                  {owner && m.role !== "owner"
                    ? <Select size="xs" w={110} data={["editor", "viewer"]} value={m.role} allowDeselect={false}
                        aria-label={`Role of ${m.name}`} onChange={(v) => v && v !== m.role && change.mutate({ m, to: v })} />
                    : <RoleBadge role={m.role} />}
                </Table.Td>
                <Table.Td>{m.status === "invited" && <Badge size="sm" color="yellow" variant="light">invited</Badge>}</Table.Td>
                <Table.Td>
                  {owner && m.role !== "owner" && (
                    <Group gap={4} justify="flex-end" wrap="nowrap">
                      {m.status === "active" && <Button size="compact-xs" variant="subtle" onClick={() => setHanding(m)}>Make owner</Button>}
                      <Button size="compact-xs" variant="subtle" color="red" onClick={() => remove.mutate(m)}
                        aria-label={`Remove ${m.name}`}>{m.status === "invited" ? "Withdraw" : "Remove"}</Button>
                    </Group>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        {owner ? (
          <form onSubmit={(e) => { e.preventDefault(); invite.mutate(); }}>
            <Stack gap={6}>
              <Group align="flex-end" gap="xs" wrap="nowrap">
                <TextInput style={{ flex: 1 }} label="Invite" placeholder="their e-mail address, or their exact name" value={who}
                  onChange={(e) => setWho(e.currentTarget.value)} data-testid="invite-who" />
                <Select w={120} label="as" data={["editor", "viewer"]} value={role} onChange={(v) => setRole(v ?? "viewer")}
                  allowDeselect={false} data-testid="invite-role" />
                <Button type="submit" loading={invite.isPending} disabled={!who.trim()} data-testid="invite-send">Invite</Button>
              </Group>
              <Text size="xs" c="dimmed">{ROLE_HELP[role]}. Only accounts an administrator has activated can be invited;
                they accept the invitation on their projects page. Files in this project count against your storage.</Text>
              <ErrorBox error={invite.error} />
            </Stack>
          </form>
        ) : (
          <Group justify="space-between">
            <Text size="sm" c="dimmed">Only the owner invites and changes roles.</Text>
            {me && <Button size="xs" variant="default" color="red" loading={leave.isPending}
              onClick={() => leave.mutate(me.user_id)} data-testid="leave-project">Leave this project</Button>}
          </Group>
        )}
      </Stack>
      <Modal opened={!!handing} onClose={() => setHanding(null)} title="Hand the project over?" centered>
        <Text size="sm">{handing?.name} becomes the owner: they can share, rename and delete it, and its files count against
          their storage. You stay as an editor.</Text>
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setHanding(null)}>Cancel</Button>
          <Button loading={hand.isPending} onClick={() => handing && hand.mutate(handing)} data-testid="hand-over">Hand over</Button>
        </Group>
      </Modal>
    </Modal>
  );
}
