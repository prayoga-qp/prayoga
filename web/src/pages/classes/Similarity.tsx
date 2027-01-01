// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Similar answers (1.0.1): on the assignment page, for the class's teacher and TAs only - a flag for review, never a
// verdict or a penalty; students never see it. Each run is on the server and audited (who, when, the settings).
import { Alert, Anchor, Badge, Button, Card, Group, Modal, SegmentedControl, SimpleGrid, Stack, Table, Text } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { NumberField } from "../../components/NumberField";
import { ErrorBox, notifyError } from "../../components/Errors";
import { Markdown } from "../../components/Markdown";
import { download, formatDate, get, patch, type AssignmentInfo, type ClassInfo, type SimilarPair, type SimilarityResult } from "../../lib/api";

type Row = SimilarPair & { question: number };
type SortKey = "flagged" | "score" | "containment" | "question" | "a" | "b";
const pct = (x: number) => `${Math.round(100 * x)} %`;

/** The section: run the check, the pairs above the threshold (sortable), each pair side by side, the CSV. */
export function SimilarAnswers({ a, k }: { a: AssignmentInfo; k: ClassInfo }) {
  const staff = k.my_role === "teacher" || k.my_role === "ta";
  const [mode, setMode] = useState<"latest" | "all">("latest");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "flagged", desc: true });
  const [open, setOpen] = useState<Row | null>(null);
  const run = useMutation({ mutationFn: () => get<SimilarityResult>(`/assignments/${a.id}/similarity?submissions=${mode}`) });
  const rows = useMemo<Row[]>(() => {
    const out = (run.data?.questions ?? []).flatMap((q) => q.pairs.map((p) => ({ ...p, question: q.number })));
    const val = (r: Row): string | number => sort.key === "a" ? r.a.student : sort.key === "b" ? r.b.student
      : sort.key === "flagged" ? (r.flagged ? 1 : 0) : r[sort.key];
    return out.sort((x, y) => {
      const u = val(x), v = val(y); const c = u < v ? -1 : u > v ? 1 : 0;
      return (sort.desc ? -c : c) || y.score - x.score;           // ties: the higher score first
    });
  }, [run.data, sort]);
  if (!staff || !a.questions?.length) return null;
  const th = (key: SortKey, label: string) => (
    <Table.Th style={{ cursor: "pointer" }} onClick={() => setSort((s) => ({ key, desc: s.key === key ? !s.desc : key === "flagged" || key === "score" || key === "containment" }))}
      data-testid={`similar-sort-${key}`}>{label}{sort.key === key ? (sort.desc ? " ▼" : " ▲") : ""}</Table.Th>);
  return (
    <Card withBorder data-testid="similar-answers">
      <Stack gap="xs">
        <Group justify="space-between">
          <Text fw={600}>Similar answers</Text>
          <Badge variant="light" color="gray">teacher and TAs only</Badge>
        </Group>
        <Text size="xs" c="dimmed">Pairs of students whose free-text answers to a question share phrases, the flagged ones
          first. A flag for you to review, never a verdict or a penalty; students do not see it. Numbers, the question's own
          text and phrasing that most of the class uses are left out. Each run is logged.</Text>
        <Group gap="xs" align="flex-end">
          <SegmentedControl size="xs" value={mode} onChange={(v) => setMode(v as "latest" | "all")} data-testid="similar-mode"
            data={[{ value: "latest", label: "Latest submissions" }, { value: "all", label: "All submissions" }]} />
          <Button size="xs" onClick={() => run.mutate()} loading={run.isPending} data-testid="similar-run">Run the check</Button>
          {run.data && <Button size="xs" variant="default" data-testid="similar-csv" onClick={() => download(
            `/assignments/${a.id}/similarity.csv?submissions=${mode}`, `${a.title.replace(/[^A-Za-z0-9._-]+/g, "_")}_similar_answers.csv`)
            .catch(notifyError)}>CSV</Button>}
        </Group>
        <Threshold k={k} />
        <ErrorBox error={run.error} />
        {run.data && <>
          <Text size="sm" data-testid="similar-summary">{run.data.flagged} flagged of {run.data.pairs} pair{run.data.pairs === 1 ? "" : "s"} listed
            {" "}({run.data.submissions === "latest" ? "latest submissions" : "all submissions"}; flagged at {pct(run.data.threshold)} similar
            or {pct(run.data.containment)} of the shorter answer, listed from {pct(run.data.floor)}).</Text>
          <Text size="xs" c="dimmed" data-testid="similar-questions">
            {run.data.questions.map((q) => `Q${q.number}: ${q.compared} compared${q.skipped_short ? `, ${q.skipped_short} too short` : ""}, `
              + `${q.common_dropped} common phrase${q.common_dropped === 1 ? "" : "s"} left out`).join(" · ")}</Text>
          {run.data.questions.filter((q) => q.common_heavy).map((q) => (
            <Alert key={q.id} color="yellow" p="xs" data-testid={`similar-common-${q.number}`}><Text size="xs">
              Q{q.number}: {q.common_dropped} phrases were in {pct(run.data!.common_share)} or more of the answers and were left
              out - on average {pct(q.common_share_of_answer)} of an answer. That is a lot: if a large group copied from one
              source, this check does not show it. Read those answers directly.</Text></Alert>))}
          {!!rows.length && <Table striped withTableBorder fz="sm" data-testid="similar-pairs">
            <Table.Thead><Table.Tr>{th("flagged", "Flag")}{th("question", "Question")}{th("score", "Similarity")}{th("containment", "Of the shorter")}
              {th("a", "Student")}{th("b", "Student")}<Table.Th>Note</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {rows.map((r, i) => (
                <Table.Tr key={`${r.question}-${r.a.submission_id}-${r.b.submission_id}`} data-testid={`similar-row-${i}`}>
                  <Table.Td>{r.flagged ? <Badge size="xs" color="orange" data-testid={`similar-flag-${i}`}>
                    {r.flagged_by.map((b) => b === "score" ? "similar" : "of the shorter").join(" + ")}</Badge> : null}</Table.Td>
                  <Table.Td>Q{r.question}</Table.Td><Table.Td>{pct(r.score)}</Table.Td><Table.Td>{pct(r.containment)}</Table.Td>
                  <Table.Td>{r.a.student}{r.a.roll_number ? ` (${r.a.roll_number})` : ""}</Table.Td>
                  <Table.Td>{r.b.student}{r.b.roll_number ? ` (${r.b.roll_number})` : ""}</Table.Td>
                  <Table.Td>{r.same_values.length ? <Text size="xs" c="dimmed">same value {r.same_values.join(", ")} (not counted)</Text> : null}</Table.Td>
                  <Table.Td><Button size="compact-xs" variant="subtle" onClick={() => setOpen(r)} data-testid={`similar-open-${i}`}>Side by side</Button></Table.Td>
                </Table.Tr>))}
            </Table.Tbody>
          </Table>}
        </>}
      </Stack>
      {open && <PairModal r={open} onClose={() => setOpen(null)} />}
    </Card>
  );
}

function Threshold({ k }: { k: ClassInfo }) {
  const qc = useQueryClient();
  const d = k.similarity_defaults ?? { threshold: 0.3, containment: 0.7 };
  const t = k.similarity_threshold ?? d.threshold, tc = k.similarity_containment ?? d.containment;
  const isDefault = k.similarity_threshold == null && k.similarity_containment == null;
  const [value, setValue] = useState<number | "">(Math.round(100 * t));
  const [cont, setCont] = useState<number | "">(Math.round(100 * tc));
  const save = useMutation({
    mutationFn: () => patch(`/classes/${k.id}`, { similarity_threshold: Number(value) / 100, similarity_containment: Number(cont) / 100 }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["class", k.id] }),
  });
  return (
    <Group gap="xs" align="flex-end">
      <Text size="xs">Flagged at {pct(t)} similar or {pct(tc)} of the shorter answer
        {isDefault ? " (the defaults, to be calibrated in the pilot)" : " (this class's settings)"}.</Text>
      {k.can.edit && <><NumberField size="xs" w={110} min={1} max={100} label="Similar (%)" value={value}
        onChange={(v) => setValue(v === "" ? "" : Number(v))} data-testid="similar-threshold" />
        <NumberField size="xs" w={110} min={1} max={100} label="Of the shorter (%)" value={cont}
          onChange={(v) => setCont(v === "" ? "" : Number(v))} data-testid="similar-containment" />
        <Button size="xs" variant="default" onClick={() => save.mutate()} loading={save.isPending}
          disabled={value === "" || cont === ""} data-testid="similar-threshold-save">Set for the class</Button></>}
      <ErrorBox error={save.error} />
    </Group>
  );
}

function PairModal({ r, onClose }: { r: Row; onClose: () => void }) {
  const side = (s: Row["a"]) => (
    <Stack gap={4}>
      <Group gap="xs"><Text fw={600} size="sm">{s.student}</Text>{s.roll_number && <Text size="xs" c="dimmed">{s.roll_number}</Text>}</Group>
      <Text size="xs" c="dimmed">Submission {s.submission}{s.latest ? " (latest)" : ""} · {s.submitted_at ? formatDate(s.submitted_at) : ""}{s.late ? " · late" : ""}
        {s.project_id && <> · <Anchor component={Link} to={`/projects/${s.project_id}`} size="xs" data-testid={`similar-snapshot-${s.submission_id}`}>snapshot</Anchor></>}</Text>
      <Card withBorder p="xs"><Markdown source={s.answer} math /></Card>
    </Stack>);
  return (
    <Modal opened onClose={onClose} size="xl" centered title={`Q${r.question}: ${pct(r.score)} of their phrases in common, ${pct(r.containment)} of the shorter answer`}>
      <Stack>
        <Alert color="gray" p="xs"><Text size="xs">For review: similar wording can have good reasons (a shared source, the same
          method, working together where allowed). Read both before drawing any conclusion.</Text></Alert>
        <SimpleGrid cols={2} data-testid="similar-side-by-side">{side(r.a)}{side(r.b)}</SimpleGrid>
      </Stack>
    </Modal>
  );
}
