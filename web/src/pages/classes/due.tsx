// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Due dates as people read them: "due in N days", "due today", "overdue" (red), and the submission's judgement.
import { Anchor, Card, Group, Text, TextInput } from "@mantine/core";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { formatDate, get, type DueSoon as DueSoonRow, type NextDue, type Submission } from "../../lib/api";

const DAY = 86_400_000;

/** Calendar days from ``now`` to ``iso`` (local time): 0 = today, 1 = tomorrow. */
function dayDiff(iso: string, now: Date): number {
  const d = new Date(iso);
  const a = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const b = Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  return Math.round((b - a) / DAY);
}

export function dueRelative(iso: string, now: Date = new Date()): { text: string; color?: string } {
  if (new Date(iso).getTime() < now.getTime()) return { text: "overdue", color: "red" };
  const n = dayDiff(iso, now);
  if (n <= 0) return { text: "due today", color: "orange" };
  return { text: `due in ${n} day${n === 1 ? "" : "s"}` };
}

/** "<date> · due in 3 days" (the date prominent; "overdue" in red). */
export function DueDate({ iso, now, testId }: { iso: string | null; now?: Date; testId?: string }) {
  if (!iso) return <Text size="sm" c="dimmed" data-testid={testId}>no due date</Text>;
  const r = dueRelative(iso, now);
  return (
    <Text size="sm" fw={600} data-testid={testId}>{formatDate(iso, true)}
      <Text span size="sm" fw={r.color === "red" ? 600 : 400} c={r.color ?? "dimmed"}> · {r.text}</Text></Text>
  );
}

/** The class card's line: "Next due: <assignment> · <date>", "Overdue" in red. */
export function NextDueLine({ next }: { next: NextDue }) {
  return (
    <Text size="xs" mt={4} data-testid="class-next-due">
      <Text span size="xs" c="dimmed">Next due: </Text>{next.title} · {formatDate(next.due_at, true)}
      {next.overdue && <Text span size="xs" c="red" fw={600}> · Overdue</Text>}
    </Text>
  );
}

/** How a submission stands against the due date: "late", "on time", and the date it was judged against when the
 *  due date has moved since ("on time (due date then: 3 Dec 2026)"). */
export function submissionTiming(s: Pick<Submission, "late" | "due_at">, currentDue: string | null): string {
  const moved = (s.due_at ?? null) !== (currentDue ?? null)
    && !(s.due_at && currentDue && new Date(s.due_at).getTime() === new Date(currentDue).getTime());
  const then = moved ? ` (due date then: ${s.due_at ? formatDate(s.due_at, true) : "none"})` : "";
  return `${s.late ? "late" : "on time"}${then}`;
}

/** The name if set, else the e-mail; the e-mail beside the name only when they differ. */
export function personLabel(name: string | null | undefined, email: string | null | undefined): { main: string; sub: string | null } {
  const main = (name || "").trim() || email || "";
  return { main, sub: email && email !== main ? email : null };
}

/** Home, for a student: the assignments due in the next 7 days (and overdue ones) not yet submitted. */
export function DueSoon() {
  const q = useQuery({ queryKey: ["me-due"], queryFn: () => get<DueSoonRow[]>("/me/due?days=7") });
  const rows = Array.isArray(q.data) ? q.data : [];
  if (!rows.length) return null;
  return (
    <Card withBorder data-testid="due-soon">
      <Group justify="space-between" mb="xs">
        <Text fw={600}>Due soon</Text>
        <Anchor component={Link} to="/classes" size="sm">Classes</Anchor>
      </Group>
      {rows.map((r) => {
        const rel = dueRelative(r.due_at);
        return (
          <Group key={r.assignment_id} gap="xs" wrap="nowrap">
            <Anchor component={Link} to={`/assignments/${r.assignment_id}`} size="sm" fw={500}>{r.title}</Anchor>
            <Text size="xs" c="dimmed">{r.class_title}</Text>
            <Text size="sm">{formatDate(r.due_at, true)}</Text>
            <Text size="sm" c={rel.color ?? "dimmed"} fw={rel.color === "red" ? 600 : 400}>{rel.text}</Text>
          </Group>
        );
      })}
    </Card>
  );
}

/** A due date as a date and a time (19 Dec: a datetime field without its time gave an empty value, and Save cleared
 *  the due date). The time defaults to 23:59 when only a date is given; a time without a date is refused. ``value``
 *  and ``onChange``: "YYYY-MM-DDTHH:MM" (local time) or "" (no due date); ``onValid``: whether it can be saved. */
export function DueInput({ value, onChange, label = "Due", description, onValid }: { value: string; label?: string;
    description?: string; onChange: (v: string) => void; onValid?: (ok: boolean) => void }) {
  const [date, setDate] = useState(value ? value.slice(0, 10) : "");
  const [time, setTime] = useState(value ? value.slice(11, 16) : "");
  const set = (d: string, t: string) => {
    setDate(d); setTime(t);
    onChange(d ? `${d}T${t || "23:59"}` : "");
    onValid?.(!(t && !d));
  };
  return (
    <Group align="flex-start" gap="xs" data-testid="due-input">
      <TextInput label={label} type="date" value={date} onChange={(e) => set(e.currentTarget.value, time)} w={180}
        description={description} data-testid="due-date" error={time && !date ? "add a date" : undefined} />
      <TextInput label="Time" type="time" value={time} onChange={(e) => set(date, e.currentTarget.value)} w={130}
        placeholder="23:59" description={date && !time ? "23:59 if left empty" : undefined} data-testid="due-time" />
    </Group>
  );
}
