// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Classes: the classes I teach, assist or take; my join requests waiting for an answer; joining with a code; a new
// class (teachers); asking to teach (everyone else - an administrator decides).
import { Alert, Badge, Button, Card, Group, Modal, Select, SimpleGrid, Stack, Text, TextInput, Textarea } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { PageTitle } from "../../components/Layout";
import { formatDate, get, post, TEACHER_REQUEST, type ClassInfo, type ClassList } from "../../lib/api";
import { NextDueLine } from "./due";

export const ROLE_LABEL: Record<string, string> = { teacher: "Teacher", ta: "TA", student: "Student" };
export const STATUS_COLOR: Record<string, string> = { draft: "gray", open: "teal", closed: "dark" };

export function StatusBadge({ status }: { status: string }) {
  return <Badge variant="light" color={STATUS_COLOR[status] ?? "gray"}>{status}</Badge>;
}

export function Classes() {
  const q = useQuery({ queryKey: ["classes"], queryFn: () => get<ClassList>("/classes") });
  const [joining, setJoining] = useState(false);
  const [creating, setCreating] = useState(false);
  const [asking, setAsking] = useState(false);
  if (q.error) return <ErrorBox error={q.error} />;
  const data = q.data;
  return (
    <Stack>
      <PageTitle title="Classes">
        <Button variant="default" onClick={() => setJoining(true)} data-testid="join-class">Join a class</Button>
        {data?.can_teach
          ? <Button onClick={() => setCreating(true)} data-testid="new-class">New class</Button>
          : <Button variant="subtle" onClick={() => setAsking(true)} data-testid="ask-to-teach">I want to teach</Button>}
      </PageTitle>
      {!!data?.requests.length && (
        <Card withBorder data-testid="my-requests">
          <Text fw={600} size="sm" mb={4}>Waiting for approval</Text>
          {data.requests.map((r) => (
            <Text size="sm" key={r.class_id}>{r.title}{r.term ? ` (${r.term})` : ""} · {r.teacher} · asked {formatDate(r.requested_at)}</Text>
          ))}
        </Card>
      )}
      {data && !data.classes.length && !data.requests.length && (
        <Text c="dimmed" size="sm">No classes yet. Your teacher gives you a code to join with.</Text>
      )}
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        {data?.classes.map((k) => <ClassCard key={k.id} k={k} />)}
      </SimpleGrid>
      <JoinModal opened={joining} onClose={() => setJoining(false)} />
      <NewClassModal opened={creating} onClose={() => setCreating(false)} groups={data?.teaching_groups ?? []} />
      <AskToTeachModal opened={asking} onClose={() => setAsking(false)} />
    </Stack>
  );
}

function ClassCard({ k }: { k: ClassInfo }) {
  return (
    <Card withBorder component={Link} to={`/classes/${k.id}`} data-testid="class-card">
      <Group justify="space-between" wrap="nowrap">
        <Text fw={600}>{k.title}</Text>
        <StatusBadge status={k.status} />
      </Group>
      <Text size="sm" c="dimmed">{[k.term, k.teacher].filter(Boolean).join(" · ")}</Text>
      <Group gap={6} mt="xs">
        <Badge variant="outline" size="sm">{k.my_role ? ROLE_LABEL[k.my_role] : "Admin view"}</Badge>
        <Text size="xs" c="dimmed">{k.students} student{k.students === 1 ? "" : "s"}
          {k.requests ? ` · ${k.requests} waiting` : ""}</Text>
      </Group>
      {k.next_due && <NextDueLine next={k.next_due} />}
    </Card>
  );
}

export function JoinModal({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const [code, setCode] = useState("");
  const [message, setMessage] = useState("");
  const [roll, setRoll] = useState("");
  const qc = useQueryClient();
  const join = useMutation({
    mutationFn: () => post<{ title: string; status: string }>("/classes/join", { code, message, roll_number: roll }),
    onSuccess: (r) => {
      notifyOk(`Asked to join “${r.title}”: the teacher or a TA approves it.`);
      qc.invalidateQueries({ queryKey: ["classes"] });
      setCode(""); setMessage(""); setRoll(""); onClose();
    },
  });
  return (
    <Modal opened={opened} onClose={onClose} title="Join a class" centered>
      <Stack>
        <TextInput label="Code" description="From your teacher, e.g. ABCD-EFGH" value={code} data-testid="join-code"
          onChange={(e) => setCode(e.currentTarget.value)} />
        <TextInput label="Roll number" description="as your institute gives it; the marks sheet lists students by it"
          value={roll} maxLength={40} onChange={(e) => setRoll(e.currentTarget.value)} data-testid="join-roll" />
        <Textarea label="Note to the teacher (optional)" value={message}
          onChange={(e) => setMessage(e.currentTarget.value)} maxLength={1000} autosize minRows={2} />
        <Alert color="gray" p="xs"><Text size="xs">While you are a student in an open class, the illustrative projects
          and your copies of them are hidden; they come back when the class closes.</Text></Alert>
        <ErrorBox error={join.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => join.mutate()} loading={join.isPending} disabled={code.trim().length < 4}
            data-testid="join-send">Ask to join</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** ``groups``: where the teacher may make it (G3); a choice only when there are several. */
function NewClassModal({ opened, onClose, groups }: { opened: boolean; onClose: () => void; groups: { id: string; name: string }[] }) {
  const [title, setTitle] = useState("");
  const [term, setTerm] = useState("");
  const [group, setGroup] = useState<string | null>(null);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const create = useMutation({
    mutationFn: () => post<ClassInfo>("/classes", { title, term, ...(group ? { group_id: group } : {}) }),
    onSuccess: (k) => { qc.invalidateQueries({ queryKey: ["classes"] }); onClose(); navigate(`/classes/${k.id}`); },
  });
  return (
    <Modal opened={opened} onClose={onClose} title="New class" centered>
      <Stack>
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-testid="class-title" />
        <TextInput label="Term" placeholder="e.g. Spring 2027" value={term} onChange={(e) => setTerm(e.currentTarget.value)} />
        {groups.length > 1 && <Select label="Group" placeholder="the group it belongs to" value={group} onChange={setGroup}
          data={groups.map((g) => ({ value: g.id, label: g.name }))} data-testid="class-group" />}
        <Text size="xs" c="dimmed">It starts as a draft: add assignments, then open it and give the students its code.</Text>
        <ErrorBox error={create.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => create.mutate()} loading={create.isPending} disabled={!title.trim() || (groups.length > 1 && !group)}
            data-testid="class-create">Create</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

export function AskToTeachModal({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const [message, setMessage] = useState("");
  const qc = useQueryClient();
  const ask = useMutation({
    mutationFn: () => post("/me/access-requests", { limit_key: TEACHER_REQUEST, message }),
    onSuccess: () => {
      notifyOk("Your request to teach is sent: an administrator decides.");
      qc.invalidateQueries({ queryKey: ["access-requests"] });
      setMessage(""); onClose();
    },
    onError: (e) => notifyError(e),
  });
  return (
    <Modal opened={opened} onClose={onClose} title="I want to teach with PRAYOGA" centered>
      <Stack>
        <Text size="sm">Teachers make classes and hand out assignments. An administrator decides; you get a notice.</Text>
        <Textarea label="What do you want to teach?" value={message} onChange={(e) => setMessage(e.currentTarget.value)}
          autosize minRows={2} maxLength={2000} data-testid="teach-reason" />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => ask.mutate()} loading={ask.isPending} disabled={message.trim().length < 3}
            data-testid="teach-send">Send</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
