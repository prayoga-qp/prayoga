// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// "Wannier run (zip)": a finished Wannier run made elsewhere (another server, a laptop), uploaded and checked here, so
// Properties can use its own files (route w90). Large files go in parts and resume after a lost connection.
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Badge, Button, FileInput, Group, MultiSelect, Progress, SegmentedControl, Stack, Text, TextInput } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { notifyError } from "../../components/Errors";
import { formatBytes, get, post, uploadFile, type Job } from "../../lib/api";
import { importProject } from "../../lib/wannier";

const FINAL = ["succeeded", "failed", "cancelled"];
/** How often the import job is asked about (ms); the tests shorten it. */
export const IMPORT_POLL = { ms: 2000 };

/** Upload (in parts), then the wannier.import job, followed until it ends. ``serverFiles`` (administrators): names in
 *  the server's import folder instead of uploads. */
export async function importWannierRun(files: File[], opts: { efermi?: number | null; seed?: string; serverFiles?: string[] },
                                       onStage: (s: string, fraction?: number) => void,
                                       poll = (ms: number) => new Promise((r) => setTimeout(r, ms))): Promise<Job> {
  const project = await importProject();
  const ids: string[] = [];
  if (opts.serverFiles?.length) files = [];
  const total = files.reduce((a, f) => a + f.size, 0);
  let before = 0;
  for (const f of files) {
    onStage(`uploading ${f.name}`, before / total);
    const stored = await uploadFile(project.id, f, (fr) => onStage(`uploading ${f.name}`, (before + fr * f.size) / total),
      { extra: { purpose: "wannier_import" } });
    before += f.size;
    ids.push(stored.id);
  }
  onStage("checking the run on the server");
  let job = await post<Job>("/jobs", { kind: "wannier.import", project_id: project.id, params: {
    ...(opts.serverFiles?.length ? { server_files: opts.serverFiles } : { files: ids }),
    ...(opts.efermi != null ? { efermi: opts.efermi } : {}), ...(opts.seed ? { seed: opts.seed } : {}) } });
  while (!FINAL.includes(job.status)) {
    await poll(IMPORT_POLL.ms);
    job = await get<Job>(`/jobs/${job.id}`);
    if (job.message) onStage(job.message, job.progress ?? undefined);
  }
  return job;
}

export function WannierImportPanel({ onImported, using }: { onImported: (run: Job) => void; using?: boolean }) {
  const [files, setFiles] = useState<File[]>([]);
  const [efermi, setEfermi] = useState<number | string>("");
  const [seed, setSeed] = useState("");
  const [stage, setStage] = useState<{ text: string; fraction?: number } | null>(null);
  const [from, setFrom] = useState<"upload" | "server">("upload");
  const [serverFiles, setServerFiles] = useState<string[]>([]);
  const server = useQuery({ queryKey: ["wannier-import-server-files"], retry: false,
    queryFn: () => get<{ enabled: boolean; files: { name: string; bytes: number; modified: string }[] }>("/wannier/import/server-files") });
  const canServer = !!server.data?.enabled && server.data.files.length > 0;
  const fromServer = canServer && from === "server";
  const qc = useQueryClient();
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const go = useMutation({
    mutationFn: () => importWannierRun(fromServer ? [] : files, { efermi: efermi === "" ? null : Number(efermi),
      seed: seed.trim() || undefined, serverFiles: fromServer ? serverFiles : undefined },
      (text, fraction) => setStage({ text, fraction })),
    onSuccess: () => { setStage(null); qc.invalidateQueries({ queryKey: ["wannier-runs"] }); qc.invalidateQueries({ queryKey: ["me"] }); },
    onError: (e) => { setStage(null); notifyError(e); },
  });
  const job = go.data;
  const r: any = job?.result ?? {};
  const imp = r.imported;
  return (
    <Stack gap="xs" data-testid="wannier-import">
      <Text size="sm">A finished Wannier run from another PRAYOGA server or your laptop: its <b>Export for another server</b> zip
        (one file), or the run zip together with its postw90 zip. Properties then uses the run's own files (route w90,
        symmetrisation, spin currents), after checking that they belong together.</Text>
      {canServer && (
        <SegmentedControl size="xs" value={from} onChange={(v) => setFrom(v as "upload" | "server")} data-testid="import-from"
          data={[{ value: "upload", label: "Upload" }, { value: "server", label: "From the server's folder (administrators)" }]} />
      )}
      {fromServer ? (
        <MultiSelect label="Files in the server's import folder (one or two zips)" maxValues={2} value={serverFiles}
          onChange={setServerFiles} data-testid="import-server-files"
          data={server.data!.files.map((f) => ({ value: f.name, label: `${f.name} (${formatBytes(f.bytes)})` }))} />
      ) : (
        <>
          <FileInput label="Files (one or two zips)" multiple accept=".zip" value={files} onChange={(v) => setFiles((v ?? []).slice(0, 2))}
            placeholder="…_wannier_export.zip, or …_wannier_run.zip + …_postw90_files.zip" clearable data-testid="import-files" />
          {files.length > 0 && <Text size="xs" c="dimmed">{files.map((f) => `${f.name} (${formatBytes(f.size)})`).join(" · ")}
            {files.some((f) => f.size > 64 * 1024 * 1024) ? " · sent in parts: if the connection breaks, choose the same files again to resume" : ""}</Text>}
        </>
      )}
      <Group grow>
        <NumberField label="E_F (eV), only if the files lack it" value={efermi} onChange={setEfermi} decimalScale={6} />
        <TextInput label="Seed, only if the files hold several runs" value={seed} onChange={(e) => setSeed(e.currentTarget.value)} />
      </Group>
      <Group>
        <Button title={runNote ?? undefined} onClick={() => go.mutate()} loading={go.isPending} disabled={!!runNote || fromServer ? !serverFiles.length : !files.length}
          data-testid="import-run">Import</Button>
      </Group>
      {stage && <Stack gap={2}><Text size="xs">{stage.text}</Text>{stage.fraction != null && <Progress value={100 * stage.fraction} size="sm" />}</Stack>}
      {job && job.status === "failed" && (
        <Alert color="red" title="Not imported" data-testid="import-refused">
          <Text size="sm">{job.error}</Text>
          <Text size="xs" c="dimmed" mt={4}>The run, the model and the postw90 files must come from the same Wannierisation.
            An administrator can import a run whose bands differ by more than 50 meV.</Text>
        </Alert>
      )}
      {job && job.status === "succeeded" && (
        <Stack gap={4} data-testid="import-report">
          <Group gap="xs">
            <Badge color={imp?.verdict === "ok" ? "green" : "yellow"}>{imp?.verdict === "ok" ? "imported" : "imported with warnings"}</Badge>
            <Text size="sm">{r.seed} · {r.num_wann} functions · {r.spin} · E_F {r.efermi_eV} eV</Text>
          </Group>
          {imp?.band_check && <Text size="xs">Model against the .chk / .eig: largest difference {imp.band_check.max_meV.toFixed(3)} meV
            at {imp.band_check.k_points.length} k-points of the Wannierisation mesh.</Text>}
          {(r.warnings ?? []).map((w: string) => <Alert key={w} color="yellow" p="xs"><Text size="xs">{w}</Text></Alert>)}
          {(imp?.sources ?? []).map((s: any) => <Text key={s.sha256} size="xs" c="dimmed">{s.name} · {formatBytes(s.bytes)} · sha256 {s.sha256}</Text>)}
          <Group><Button onClick={() => onImported(job)} loading={using} data-testid="use-imported">Use this model</Button></Group>
        </Stack>
      )}
    </Stack>
  );
}
