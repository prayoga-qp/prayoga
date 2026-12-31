// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Freeze & Attach (classes A7b): a student fixes a figure, a table or a number from a finished run of their copy to an
// answer. The platform keeps an unchangeable copy with where it came from (the run, its parameters and times, the
// file's SHA-256, when it was frozen); a later run can be frozen instead. Shown on the answers, the snapshot page and
// to the teacher and TAs.
import { Accordion, Alert, Badge, Button, Card, Group, Image, Modal, Popover, Radio, ScrollArea, Select, Stack, Table, Text,
  TextInput } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ErrorBox, notifyError } from "../../components/Errors";
import { useKindLabel } from "../../components/Jobs";
import { del, download, fileBlob, formatBytes, formatDate, get, post, type AnswerEntry, type FrozenAttachment } from "../../lib/api";

/** Why a frozen output may be out of date. */
export function staleText(stale: string[]): string {
  const parts = [stale.includes("setup_changed") && "your set-up was saved again",
    stale.includes("newer_run") && "a newer run of the same calculation finished"].filter(Boolean);
  return `Since you froze this, ${parts.join(" and ")}.`;
}

/** Where a frozen output came from. */
export function Provenance({ a }: { a: FrozenAttachment }) {
  const label = useKindLabel();
  const p = a.provenance;
  return (
    <Popover width={360} position="bottom-start" withArrow shadow="md">
      <Popover.Target>
        <Button size="compact-xs" variant="subtle" data-testid={`provenance-${a.id}`}>where from</Button>
      </Popover.Target>
      <Popover.Dropdown>
        <Stack gap={2}>
          <Text size="xs"><b>Run</b> {p.kind ? label(String(p.kind)) : ""} · <Text span ff="monospace" size="xs">{String(p.job_id ?? "").slice(0, 8)}</Text></Text>
          <Text size="xs"><b>Finished</b> {formatDate(String(p.finished_at ?? ""), true)}</Text>
          <Text size="xs"><b>Frozen</b> {formatDate(a.frozen_at, true)}</Text>
          {!!p.figure && <Text size="xs"><b>Figure</b> {String(p.figure)}{p.svg ? " (+ SVG)" : ""} · {String(p.drawn ?? "")}</Text>}
          {!!p.view_state && Object.keys(p.view_state as object).length > 0 && <Text size="xs"><b>View</b> {JSON.stringify(p.view_state)}</Text>}
          {p.file && <Text size="xs"><b>File</b> {String(p.file)}</Text>}
          {!!p.quantity && <Text size="xs"><b>Quantity</b> {String(p.quantity)}{p.unit ? ` (${String(p.unit)})` : ""}</Text>}
          {p.path && <Text size="xs"><b>Where</b> {String(p.path)}</Text>}
          {!!p.table && <Text size="xs"><b>Table</b> {String(p.table)}, row {String(p.row)}{p.row_label ? ` (${String(p.row_label)})` : ""}, {String(p.column)}</Text>}
          {a.sha256 && <Text size="xs" ff="monospace" title={a.sha256}>SHA-256 {a.sha256.slice(0, 16)}…</Text>}
          <Text size="xs" fw={700} mt={4}>Parameters</Text>
          <ScrollArea.Autosize mah={160}><Text size="xs" ff="monospace" style={{ whiteSpace: "pre-wrap" }}>
            {JSON.stringify(p.params ?? {}, null, 1)}</Text></ScrollArea.Autosize>
        </Stack>
      </Popover.Dropdown>
    </Popover>
  );
}

function FigureImage({ a }: { a: FrozenAttachment }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!a.content_type.startsWith("image/") && !/\.(png|svg|jpe?g|gif|webp)$/i.test(a.name)) return;
    let u: string | null = null;
    fileBlob(`/attachments/${a.id}/download`).then((b) => { u = URL.createObjectURL(b); setUrl(u); }).catch(() => undefined);
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [a.id, a.content_type, a.name]);
  return url ? <Image src={url} alt={a.label || a.name} maw={520} radius="sm" /> : null;
}

/** One frozen output: the figure, the table's name or the value, its label, where it came from. */
export function AttachmentView({ a, onRemove }: { a: FrozenAttachment; onRemove?: () => void }) {
  return (
    <Card withBorder p="xs" mt="xs" data-testid={`attachment-${a.id}`}>
      <Group justify="space-between" gap="xs">
        <Group gap="xs">
          <Badge size="xs" variant="light" color="indigo">frozen {a.kind}</Badge>
          {a.label && <Text size="sm" fw={500}>{a.label}</Text>}
          {a.kind === "value" && <Text size="lg" fw={700} ff="monospace" data-testid={`value-${a.id}`}>{a.value}
            {a.provenance.unit ? ` ${String(a.provenance.unit)}` : ""}</Text>}
          {a.kind !== "value" && <Text size="xs" c="dimmed">{a.name} · {formatBytes(a.size)}</Text>}
        </Group>
        <Group gap={4}>
          <Provenance a={a} />
          {a.kind !== "value" && <Button size="compact-xs" variant="subtle"
            onClick={() => download(`/attachments/${a.id}/download`, a.name).catch(notifyError)}>Download</Button>}
          {!!a.provenance.svg && <Button size="compact-xs" variant="subtle" onClick={() => download(`/attachments/${a.id}/download?format=svg`,
            String(a.provenance.svg)).catch(notifyError)}>SVG</Button>}
          {onRemove && <Button size="compact-xs" variant="subtle" color="red" onClick={onRemove}
            data-testid={`unfreeze-${a.id}`}>Remove</Button>}
        </Group>
      </Group>
      {onRemove && !!a.stale?.length && (
        <Alert color="yellow" p="xs" mt="xs" data-testid={`stale-${a.id}`}><Text size="xs">{staleText(a.stale)} If your answer
          should use the newer result, freeze it again and remove this one.</Text></Alert>)}
      {a.kind === "figure" && <FigureImage a={a} />}
    </Card>
  );
}

/** Under an answer: its frozen outputs, and Freeze & Attach while the assignment is open. */
export function FreezeArea({ assignmentId, e, editable }: { assignmentId: string; e: AnswerEntry; editable: boolean }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const remove = useMutation({ mutationFn: (id: string) => del(`/attachments/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["answers"] }), onError: (err) => notifyError(err) });
  const wants = e.question.kinds.some((k) => k !== "text");
  return (
    <div>
      {e.attachments.map((a) => <AttachmentView key={a.id} a={a} onRemove={editable ? () => remove.mutate(a.id) : undefined} />)}
      {editable && (wants || !!e.attachments.length) && (
        <Group mt="xs"><Button size="xs" variant="light" color="indigo" onClick={() => setOpen(true)}
          data-testid={`freeze-${e.question.number}`}>Freeze & Attach…</Button>
          <Text size="xs" c="dimmed">a figure, table or number from one of your finished runs</Text></Group>)}
      {open && <FreezeModal assignmentId={assignmentId} e={e} onClose={() => { setOpen(false); qc.invalidateQueries({ queryKey: ["answers"] }); }} />}
    </div>
  );
}

type Quantity = { path: string; label: string; value: number; unit: string; calculation: string };
type Candidates = {
  figures: { figure: string; name: string; svg: boolean }[];
  files: { file_id: string; name: string; kind: "figure" | "table"; size: number }[];
  quantities: Quantity[];
  advanced: { path: string; value: number }[];
  tables: { table_id: string; title: string; calculation: string; rows: number | null; columns: number | null }[];
};
type TableData = { title: string; headers: string[]; rows: unknown[][]; row_labels: (string | null)[] };

/** A small preview of a run's drawn figure (fetched from the server, not drawn here). */
function FigurePreview({ assignmentId, job, figure }: { assignmentId: string; job: string; figure: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let u: string | null = null;
    fileBlob(`/assignments/${assignmentId}/freezable/figure?job_id=${encodeURIComponent(job)}&figure=${encodeURIComponent(figure)}`)
      .then((b) => { u = URL.createObjectURL(b); setUrl(u); }).catch(() => undefined);
    return () => { if (u) URL.revokeObjectURL(u); };
  }, [assignmentId, job, figure]);
  return url ? <Image src={url} alt={figure} w={180} radius="xs" /> : <Text size="xs" c="dimmed">preview…</Text>;
}

/** Pick one value of a table: its row (with the k-point label, if any) and column. */
function TablePicker({ assignmentId, job, tableId, pick, onPick }: { assignmentId: string; job: string; tableId: string;
  pick: string; onPick: (v: string) => void }) {
  const t = useQuery({ queryKey: ["freezable-table", assignmentId, job, tableId],
    queryFn: () => get<TableData>(`/assignments/${assignmentId}/freezable/table?job_id=${encodeURIComponent(job)}&table_id=${encodeURIComponent(tableId)}`) });
  if (!t.data) return <ErrorBox error={t.error} />;
  const rows = t.data.rows.slice(0, 400);
  return (
    <ScrollArea.Autosize mah={260} data-testid="table-picker">
      <Table fz="xs" withTableBorder>
        <Table.Thead><Table.Tr><Table.Th />{t.data.headers.map((h, j) => <Table.Th key={j}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
        <Table.Tbody>
          {rows.map((r, i) => (
            <Table.Tr key={i}>
              <Table.Td c="dimmed">{t.data!.row_labels[i] ?? i}</Table.Td>
              {r.map((c, j) => {
                const key = `cell:${tableId}:${i}:${j}`;
                return <Table.Td key={j} style={{ cursor: "pointer", background: pick === key ? "var(--mantine-color-indigo-1)" : undefined }}
                  onClick={() => onPick(key)} data-testid={`cell-${i}-${j}`}>{typeof c === "number" ? Number(c.toPrecision(6)) : String(c)}</Table.Td>;
              })}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      {t.data.rows.length > rows.length && <Text size="xs" c="dimmed">The first {rows.length} of {t.data.rows.length} rows.</Text>}
    </ScrollArea.Autosize>
  );
}

/** The request for what was picked: a drawn figure, a file, a quantity / number, or a table cell. */
export function pickBody(pick: string): Record<string, unknown> {
  if (pick.startsWith("figure:")) return { figure: pick.slice(7) };
  if (pick.startsWith("file:")) return { file_id: pick.slice(5) };
  if (pick.startsWith("value:")) return { path: pick.slice(6) };
  const [, ...rest] = pick.split(":");
  const column = Number(rest.pop()), row = Number(rest.pop());
  return { table_id: rest.join(":"), row, column };
}

export function FreezeModal({ assignmentId, e, onClose }: { assignmentId: string; e: AnswerEntry; onClose: () => void }) {
  const label = useKindLabel();
  const runs = useQuery({ queryKey: ["freezable", assignmentId],
    queryFn: () => get<{ runs: { id: string; kind: string; finished_at: string }[] }>(`/assignments/${assignmentId}/freezable`) });
  const [job, setJob] = useState<string | null>(null);
  const cands = useQuery({ queryKey: ["freezable", assignmentId, job], enabled: !!job,
    queryFn: () => get<Candidates>(`/assignments/${assignmentId}/freezable?job_id=${job}`) });
  const [pick, setPick] = useState<string>("");
  const [table, setTable] = useState<string | null>(null);
  const [name, setName] = useState("");
  const go = useMutation({
    mutationFn: () => post(`/questions/${e.question.id}/attachments`, { job_id: job, ...pickBody(pick), label: name }),
    onSuccess: onClose,
  });
  const list = runs.data?.runs ?? [];
  const c = cands.data;
  const wants = (k: string) => e.question.kinds.includes(k as never);
  return (
    <Modal opened onClose={onClose} title={`Freeze & Attach to question ${e.question.number}`} size="xl" centered>
      <Stack>
        <ErrorBox error={runs.error} />
        {runs.data && !list.length && <Text size="sm" c="dimmed">No finished runs in your copy yet: run a calculation first.</Text>}
        {!!list.length && <Select label="Run" placeholder="Choose a finished run" value={job} onChange={(v) => { setJob(v); setPick(""); setTable(null); }}
          data-testid="freeze-run" data={list.map((r) => ({ value: r.id, label: `${label(r.kind)} · ${formatDate(r.finished_at, true)} · ${r.id.slice(0, 8)}` }))} />}
        {job && cands.isLoading && <Text size="sm" c="dimmed">Reading the run (its figures are drawn on the server if it has none yet)…</Text>}
        <ErrorBox error={cands.error} />
        {c && (
          <Radio.Group value={pick} onChange={setPick}>
            <Accordion multiple defaultValue={[wants("figure") ? "figures" : "quantities", "quantities"]} variant="contained">
              <Accordion.Item value="figures">
                <Accordion.Control>Figures ({c.figures.length + c.files.filter((f) => f.kind === "figure").length})</Accordion.Control>
                <Accordion.Panel>
                  <Group gap="md" align="flex-start">
                    {c.figures.map((f) => (
                      <Stack key={f.figure} gap={2} align="center">
                        <FigurePreview assignmentId={assignmentId} job={job!} figure={f.figure} />
                        <Radio value={`figure:${f.figure}`} label={f.name} size="xs" data-testid={`pick-figure-${f.name}`} />
                      </Stack>
                    ))}
                    {c.files.filter((f) => f.kind === "figure").map((f) => (
                      <Radio key={f.file_id} value={`file:${f.file_id}`} label={f.name} size="xs" data-testid={`pick-file-${f.name}`} />))}
                  </Group>
                  {!c.figures.length && !c.files.some((f) => f.kind === "figure") && <Text size="sm" c="dimmed">This run has no plots.</Text>}
                </Accordion.Panel>
              </Accordion.Item>
              <Accordion.Item value="quantities">
                <Accordion.Control>Values ({c.quantities.length})</Accordion.Control>
                <Accordion.Panel>
                  <Table fz="xs">
                    <Table.Tbody>
                      {c.quantities.map((q) => (
                        <Table.Tr key={q.path}><Table.Td w={30}><Radio value={`value:${q.path}`} aria-label={q.label}
                          data-testid={`pick-value-${q.path}`} /></Table.Td>
                          <Table.Td>{q.label}{q.calculation ? <Text span size="xs" c="dimmed"> · {q.calculation}</Text> : null}</Table.Td>
                          <Table.Td ff="monospace">{Number(q.value.toPrecision(6))} {q.unit}</Table.Td></Table.Tr>
                      ))}
                    </Table.Tbody>
                  </Table>
                  {!c.quantities.length && <Text size="sm" c="dimmed">No named values: pick one from a table below.</Text>}
                </Accordion.Panel>
              </Accordion.Item>
              <Accordion.Item value="tables">
                <Accordion.Control>A value from a table ({c.tables.length})</Accordion.Control>
                <Accordion.Panel>
                  <Select size="xs" label="Table" placeholder="Choose a table" value={table} onChange={setTable} data-testid="freeze-table"
                    data={c.tables.map((t) => ({ value: t.table_id, label: `${t.title}${t.calculation ? ` · ${t.calculation}` : ""}${t.rows ? ` (${t.rows} rows)` : ""}` }))} />
                  {table && <TablePicker assignmentId={assignmentId} job={job!} tableId={table} pick={pick} onPick={setPick} />}
                  {pick.startsWith("cell:") && <Text size="xs" mt={4} data-testid="picked-cell">Picked: row {pickBody(pick).row as number},
                    column {(pickBody(pick).column as number) + 1}</Text>}
                </Accordion.Panel>
              </Accordion.Item>
              <Accordion.Item value="files">
                <Accordion.Control>Table files ({c.files.filter((f) => f.kind === "table").length})</Accordion.Control>
                <Accordion.Panel>
                  {c.files.filter((f) => f.kind === "table").map((f) => (
                    <Radio key={f.file_id} value={`file:${f.file_id}`} label={`${f.name} (${formatBytes(f.size)})`} size="xs" mb={4}
                      data-testid={`pick-file-${f.name}`} />))}
                </Accordion.Panel>
              </Accordion.Item>
              <Accordion.Item value="advanced">
                <Accordion.Control>Parameters (advanced) ({c.advanced.length})</Accordion.Control>
                <Accordion.Panel>
                  <Text size="xs" c="dimmed" mb={4}>Versions, inputs, timings: rarely an answer.</Text>
                  {c.advanced.map((v) => (
                    <Radio key={v.path} value={`value:${v.path}`} size="xs" mb={2} label={`${v.path} = ${v.value}`} />))}
                </Accordion.Panel>
              </Accordion.Item>
            </Accordion>
          </Radio.Group>
        )}
        <TextInput label="Label (optional)" placeholder="e.g. Band structure along Γ-K-M" value={name}
          onChange={(ev) => setName(ev.currentTarget.value)} />
        <Text size="xs" c="dimmed">The platform keeps an unchangeable copy with the run's id, parameters and times; figures are
          drawn on the server from the run's stored results. To use a later run, freeze that one and remove this.</Text>
        <ErrorBox error={go.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button color="indigo" onClick={() => go.mutate()} loading={go.isPending} disabled={!job || !pick}
            data-testid="freeze-confirm">Freeze & Attach</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
