// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Step 2, "Suggest orbitals": SKFitter's suggest_orbitals (the skfitter.suggest job) ranks the orbital families the
// model lacks from the DFT orbital projections of the fitted bands; "Add" puts a family into the set-up.
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Badge, Button, Group, ScrollArea, Stack, Table, Text, Tooltip } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox } from "../../components/Errors";
import { CancelButton, JobProgress } from "../../components/Jobs";
import { post, type Job } from "../../lib/api";
import { useLiveJob } from "../../lib/hooks";
import { addFamily, applySuggested, suggestRows, type Cfg, type DftResult, type FitOptions, type SuggestChannel,
  type SuggestResult } from "../../lib/skfitter";

const pct = (x: number | null | undefined) => (x == null ? "" : `${Math.round(100 * x)} %`);

export function SuggestPanel({ projectId, dft, cfg, opts, setCfg, jobId, onJob, disabled }: {
  projectId: string; dft: DftResult; cfg: Cfg; opts: FitOptions; setCfg: (c: Cfg) => void;
  jobId?: string; onJob: (id: string) => void; disabled?: boolean;
}) {
  const [cutoff, setCutoff] = useState(0.1);
  const { job } = useLiveJob(jobId);
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const run = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: "skfitter.suggest", project_id: projectId, params: {
      dft: dft.dft, elements: dft.meta.elements, cfg, cutoff,
      opts: { add_weight_at_fermi_bands: opts.add_weight_at_fermi_bands, fermi_weight: opts.fermi_weight, fermi_window: opts.fermi_window } } }),
    onSuccess: (j) => onJob(j.id),
  });
  const busy = job && (job.status === "queued" || job.status === "running");
  const r = job?.status === "succeeded" ? (job.result as SuggestResult) : undefined;
  const has = (c: SuggestChannel) => (cfg.orbital_config[c.element] ?? []).includes(c.family);
  const stale = r && JSON.stringify(r.cfg.orbital_config) !== JSON.stringify(cfg.orbital_config);
  return (
    <Stack gap="xs" data-testid="suggest-panel">
      <Text size="xs" c="dimmed">Ranks the orbital families from the DFT orbital projections of the fitted bands (all k-points,
        weighted towards E_F as in the fit) and lists those the model lacks, with what adding each would cost.</Text>
      <Group gap="xs" align="flex-end">
        <Tooltip label="A family is suggested when its weight in a state (absolute) or in a band averaged over k (weighted) reaches this share">
          <NumberField size="xs" w={110} label="cut-off" value={cutoff} min={0.01} max={0.9} step={0.05} decimalScale={2}
            onChange={(v) => setCutoff(typeof v === "number" ? v : 0.1)} />
        </Tooltip>
        <Button title={runNote ?? undefined} size="xs" variant="light" onClick={() => run.mutate()} loading={run.isPending} disabled={!!runNote || disabled || !!busy}>
          Suggest orbitals
        </Button>
      </Group>
      <ErrorBox error={run.error} />
      {job && busy && <Group gap="xs"><JobProgress job={job} /><CancelButton job={job} /></Group>}
      {job?.status === "failed" && <ErrorBox error={new Error(job.error ?? "The suggestion failed.")} />}
      {r && (
        <Stack gap={6}>
          {stale && <Text size="xs" c="orange">Made for another orbital set: suggest again to rank the current one.</Text>}
          <Text size="xs">Bands {r.band_numbers[0]}–{r.band_numbers[1]} at {r.n_k} k-points · in the model: {r.model_channels.join(", ") || "none"}
            {" "}({r.model_parameters} parameters) · weight the model's orbitals cannot carry: {pct(r.missing_average)} per state, of which
            {" "}{pct(r.unassigned_average)} is on no atomic orbital.</Text>
          {r.unprojected_note && <Alert color="yellow" p="xs"><Text size="xs">{r.unprojected_note}</Text></Alert>}
          {Object.keys(r.extra_sites).length > 0 && (
            <Text size="xs" c="dimmed">Extra sites {Object.entries(r.extra_sites).map(([l, o]) => `${l} ${o.join(" ")}`).join(", ")}: not atoms, no
              DFT projections (their weight is in the unassigned part); kept as they are.</Text>
          )}
          <ScrollArea.Autosize mah={320}>
            <Table fz="xs" verticalSpacing={2} striped data-testid="suggest-table">
              <Table.Thead><Table.Tr>
                <Table.Th>Family</Table.Th><Table.Th>absolute</Table.Th><Table.Th>weighted</Table.Th><Table.Th>missing</Table.Th>
                <Table.Th>centre (eV)</Table.Th><Table.Th>filled</Table.Th><Table.Th>+params</Table.Th><Table.Th>symmetry groups</Table.Th><Table.Th />
              </Table.Tr></Table.Thead>
              <Table.Tbody>
                {suggestRows(r).map((c) => {
                  const hit = !c.in_model && Math.max(c.absolute, c.weighted) >= r.cutoff;
                  return (
                    <Table.Tr key={c.channel} data-suggested={hit || undefined}>
                      <Table.Td>{c.channel}{c.in_model && <Badge ml={4} size="xs" variant="light">model</Badge>}</Table.Td>
                      <Table.Td fw={hit && c.absolute >= r.cutoff ? 700 : undefined}>{c.absolute.toFixed(3)}</Table.Td>
                      <Table.Td fw={hit && c.weighted >= r.cutoff ? 700 : undefined}>{c.weighted.toFixed(3)}</Table.Td>
                      <Table.Td>{pct(c.missing_share)}</Table.Td>
                      <Table.Td>{c.centre_eV == null ? "" : c.centre_eV.toFixed(2)}</Table.Td>
                      <Table.Td>{pct(c.filled)}</Table.Td>
                      <Table.Td title={c.extra_parameters_error}>{c.extra_parameters ?? (c.extra_parameters_error ? "n/a" : "")}</Table.Td>
                      <Table.Td>{c.symmetry ? c.symmetry.groups.join(" ") + (c.symmetry.mixing ? ` +${c.symmetry.mixing} on-site` : "") : ""}</Table.Td>
                      <Table.Td>{!c.in_model && (
                        <Button size="compact-xs" variant={hit ? "light" : "subtle"} disabled={has(c)}
                          aria-label={`Add ${c.channel}`} onClick={() => setCfg(addFamily(cfg, c.element, c.family))}>
                          {has(c) ? "added" : "Add"}</Button>)}</Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </ScrollArea.Autosize>
          <Group gap="xs">
            {(["absolute", "weighted"] as const).map((m) => (
              <Button key={m} size="xs" variant="default" disabled={!r.suggested[m].length}
                onClick={() => setCfg(applySuggested(cfg, Object.fromEntries(r.suggested[m].map((c) => c.split(" "))
                  .reduce((acc, [el, f]) => acc.set(el, [...(acc.get(el) ?? []), f]), new Map<string, string[]>()))))}>
                {r.suggested[m].length ? `Add all by ${m}: ${r.suggested[m].join(", ")}` : `${m}: nothing to add`}
              </Button>
            ))}
          </Group>
          <Text size="xs" c="dimmed">absolute: largest weight in any state; weighted: largest k-average of any band; missing: share of
            what the model cannot carry; centre: projection-weighted energy (a starting on-site energy); filled: occupied share of the
            family's capacity (a nearly full family adds its electrons to the model's count); +params: parameters the model gains;
            symmetry groups: the finest split the crystal symmetry allows.</Text>
        </Stack>
      )}
    </Stack>
  );
}
