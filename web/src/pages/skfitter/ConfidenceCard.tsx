// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Step 3, the confidence card: SKFitter's confidence checks of the saved fit (skfitter.confidence, M1-M4 and M7) -
// how far a Berry-phase response (AHC, SHC) computed from the model can be trusted. A grade, never a block.
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Badge, Button, Card, Group, Stack, Table, Text, Tooltip } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox } from "../../components/Errors";
import { CancelButton, JobProgress } from "../../components/Jobs";
import { post, type Job } from "../../lib/api";
import { GRADE_COLOR, metricLine, type ConfidenceResult, type Grade } from "../../lib/skfitter";

const KEYS = ["M1", "M2", "M3", "M4", "M7"] as const;

export function GradeBadge({ grade }: { grade: Grade }) {
  return <Badge size="sm" variant="filled" color={GRADE_COLOR[grade]} data-grade={grade}>{grade === "n/a" ? "n/a" : grade}</Badge>;
}

export function ConfidenceCard({ projectId, fitJob, job, onJob }: {
  projectId: string; fitJob: Job; job: Job | undefined; onJob: (id: string) => void;
}) {
  const [win, setWin] = useState(0.5);
  const [lo, setLo] = useState<number | null>(null);
  const [hi, setHi] = useState<number | null>(null);
  const fp = (fitJob.params ?? {}) as Record<string, unknown>;
  const paramFile = (fitJob.result as { param_file?: string } | undefined)?.param_file;
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const run = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: "skfitter.confidence", project_id: projectId, params: {
      dft: fp.dft, elements: fp.elements, cfg: fp.cfg, seed: fp.seed, param_file: paramFile, window: win,
      ...(lo != null && hi != null ? { erange: [lo, hi] } : {}) } }),
    onSuccess: (j) => onJob(j.id),
  });
  const busy = job && (job.status === "queued" || job.status === "running");
  const r = job?.status === "succeeded" ? (job.result as ConfidenceResult) : undefined;
  const stale = r && paramFile && r.param_file !== paramFile;
  return (
    <Card withBorder p="sm" data-testid="confidence-card">
      <Stack gap="xs">
        <Group justify="space-between">
          <Group gap="xs"><Text fw={600}>Confidence for Berry-phase responses</Text>{r && <GradeBadge grade={r.overall} />}</Group>
          <Group gap="xs" align="flex-end">
            <Tooltip label="Energy window around E_F (for an insulator: beyond the band edges) where the states are compared">
              <NumberField size="xs" w={90} label="window (eV)" value={win} min={0.05} max={5} step={0.1} decimalScale={2}
                onChange={(v) => setWin(typeof v === "number" ? v : 0.5)} />
            </Tooltip>
            <Tooltip label="Optional: the energies (eV from E_F) where the AHC / SHC is to be quoted; graded there instead of the window">
              <Group gap={4} align="flex-end">
                <NumberField size="xs" w={80} label="range from" value={lo ?? ""} step={0.1} decimalScale={2}
                  onChange={(v) => setLo(typeof v === "number" ? v : null)} />
                <NumberField size="xs" w={70} label="to" value={hi ?? ""} step={0.1} decimalScale={2}
                  onChange={(v) => setHi(typeof v === "number" ? v : null)} />
              </Group>
            </Tooltip>
            <Button title={runNote ?? undefined} size="xs" variant="light" onClick={() => run.mutate()} loading={run.isPending}
              disabled={!!runNote || !!busy || !paramFile}>{r ? "Check again" : "Check confidence"}</Button>
          </Group>
        </Group>
        <ErrorBox error={run.error} />
        {job && busy && <Group gap="xs"><JobProgress job={job} /><CancelButton job={job} /></Group>}
        {job?.status === "failed" && <ErrorBox error={new Error(job.error ?? "The confidence checks failed.")} />}
        {!r && !busy && <Text size="xs" c="dimmed">Checks the saved fit where Berry-phase responses are decided: bands at k-points the
          fit did not see (M1, needs an off-path run in the DFT step), the gaps near E_F (M2), the orbital character (M3), the basis
          (M4) and, for a non-orthogonal model, the overlap (M7).</Text>}
        {r && (
          <>
            {stale && <Text size="xs" c="orange">Made for an earlier fit: check again.</Text>}
            <Table fz="xs" verticalSpacing={2} data-testid="confidence-table">
              <Table.Tbody>
                {KEYS.map((k) => (
                  <Table.Tr key={k}>
                    <Table.Td w={36} fw={600}>{k}</Table.Td>
                    <Table.Td w={70}><GradeBadge grade={r.metrics[k].grade} /></Table.Td>
                    <Table.Td><Text size="xs" fw={500} span>{r.metrics[k].title}</Text>
                      {metricLine(r, k) && <Text size="xs" c="dimmed">{metricLine(r, k)}</Text>}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
            <Text size="xs">Overall (worst of M1-M3): <b>{r.overall.toUpperCase()}</b>
              {r.limited_by.length > 0 && `, limited by ${r.limited_by.join(", ")}`}
              {r.flags.length > 0 && `; flags: ${r.flags.join(", ")}`}
              {" "}· window {r.energy_window_eV[0].toFixed(2)} … {r.energy_window_eV[1].toFixed(2)} eV
              {r.off_path.given ? (r.off_path.fitted ? ` · off-path run fitted, ${r.off_path.held_out} held out` : " · off-path run not fitted: all unseen")
                : " · no off-path run"}</Text>
            {r.notes.length > 0 && (
              <Alert color="gray" p="xs"><Stack gap={2}>{r.notes.map((n) => <Text key={n} size="xs">{n}</Text>)}</Stack></Alert>
            )}
            <Text size="xs" c="dimmed">Thresholds from SKFitter's calibration (Fe, Pt: AHC / SHC within 16 % / 5 % of first principles:
              green; Mn3Ir, AHC ~2x off: red). A grade is advice, never a block.</Text>
          </>
        )}
      </Stack>
    </Card>
  );
}
