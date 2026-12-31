// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Step 1: the DFT data - choose the uploaded VASP / Quantum ESPRESSO files, or import a run of a DFT project, read them,
// look at the bands. DftViews (bands and lattice) is also the DFT module's result view.
import { Accordion, Alert, Anchor, Badge, Button, FileButton, Grid, Group, ScrollArea, Select, Stack, Table, Tabs, Text, TextInput } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useDebouncedValue } from "@mantine/hooks";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { ErrorBox, notifyError } from "../../components/Errors";
import { CancelButton, JobProgress } from "../../components/Jobs";
import { FreezablePlot, FreezeRun } from "../classes/FreezeHere";
import { bandFigure } from "../../components/SkfitterPlots";
import { formatBytes, formatDate, post, uploadFile, type Job, type ProjectDetail } from "../../lib/api";
import { dftRuns, importDftRun, type DftRun } from "../../lib/qe";
import { bandView, compensatedMagnet, guessFiles, momentsText, type DftResult, type FileRole, type SkForms, type SkMemory,
  type SpinSummary } from "../../lib/skfitter";
import { StructureTab } from "./LatticeViews";
import { WrapChoice } from "../../components/WrapChoice";

type ReadInput = { code: string; files: Record<string, string>; seed: string; extra?: Partial<SkMemory> };

const COLOR_BY = [
  { value: "family", label: "Orbital family (s / p / d)" }, { value: "element", label: "Element" },
  { value: "orbital", label: "Single orbital" }, { value: "none", label: "No colouring" },
];
const SPIN = [
  { value: "side", label: "Side by side" }, { value: "overlay", label: "Overlaid" }, { value: "up", label: "Spin up only" },
  { value: "down", label: "Spin down only" },
];

export function DftStep({ project, forms, mem, update, remember, dftJob, onNext }: {
  project: ProjectDetail; forms: SkForms; mem: SkMemory; update: (m: Partial<SkMemory>) => void;
  remember: (m: Partial<SkMemory>) => void; dftJob: Job | undefined; onNext: () => void;
}) {
  const qc = useQueryClient();
  const roles = forms.files[mem.code] ?? [];
  // uploads, and copies of a DFT run's files ("Import from a DFT project")
  const uploads = useMemo(() => project.files.filter((f) => (f.kind === "input" || f.kind === "copy") && f.status === "ready"),
    [project.files]);
  const options = uploads.map((f) => ({ value: f.id, label: `${f.name}  (${formatBytes(f.size)})` }));

  // fill the file fields from the names of the uploaded files, as the desktop fills them from a folder
  useEffect(() => {
    const next = guessFiles(roles, uploads, mem.files);
    if (JSON.stringify(next) !== JSON.stringify(mem.files)) update({ files: next });
  }, [roles, uploads, mem.files, update]);

  const [uploading, setUploading] = useState(false);
  const uploadAll = async (files: File[]) => {
    setUploading(true);
    try {
      for (const f of files) await uploadFile(project.id, f);
    } catch (e) {
      notifyError(e);
    } finally {
      setUploading(false);
      qc.invalidateQueries({ queryKey: ["project", project.id] });
      qc.invalidateQueries({ queryKey: ["me"] });
    }
  };

  const fileSelect = (r: FileRole) => (
    <Select key={r.role} label={<>{r.label} {r.required ? <Badge size="xs" variant="light">required</Badge> : <Text span size="xs" c="dimmed">optional</Text>}</>}
      placeholder={uploads.length ? "Choose an uploaded file" : "Upload the file first"} data={options} value={mem.files[r.role] ?? null}
      clearable searchable nothingFoundMessage="No such file" aria-label={r.label}
      onChange={(v) => update({ files: Object.fromEntries(Object.entries({ ...mem.files, [r.role]: v ?? "" }).filter(([, x]) => x)) })} />
  );
  const missing = roles.filter((r) => r.required && !mem.files[r.role]);
  const read = useMutation({
    mutationFn: (v: ReadInput) => post<Job>("/jobs", { kind: "skfitter.dft", project_id: project.id,
      params: { dft: { code: v.code, files: v.files }, seed: v.seed } }),
    onSuccess: (j, v) => {
      remember({ dft_job: j.id, code: v.code, files: v.files, seed: v.seed, auto_read: false, ...(v.extra ?? {}) });
      qc.invalidateQueries({ queryKey: ["project", project.id] });
    },
  });
  const readNow = () => read.mutate({ code: mem.code, files: mem.files, seed: mem.seed });
  // a project made with the DFT module's "Use in SKFitter" holds the run's files: read them once, straight away
  const autoStarted = useRef(false);
  useEffect(() => {
    if (mem.auto_read && !mem.dft_job && !autoStarted.current && Object.keys(mem.files).length) {
      autoStarted.current = true;
      read.mutate({ code: mem.code, files: mem.files, seed: mem.seed });
    }
  }, [mem.auto_read, mem.dft_job, mem.code, mem.files, mem.seed, read]);
  const busy = dftJob && (dftJob.status === "queued" || dftJob.status === "running");
  const dft = dftJob?.status === "succeeded" ? (dftJob.result as DftResult) : undefined;
  const fromDft = mem.dft_source === "import" || mem.dft_source === "generate";
  // VASP / Quantum ESPRESSO files, or a run of one of the user's DFT projects
  const sourceControl = (
    <WrapChoice size="sm" value={fromDft ? "import" : mem.code} aria-label="Band data"
      data={[...forms.codes.map((c) => ({ ...c, label: `${c.label} files` })), { value: "import", label: "Import from a DFT project" }]}
      onChange={(v) => (v === "import" ? update({ dft_source: "import" }) : update({ dft_source: "upload", code: v, files: {} }))} />
  );
  const progress = dftJob && busy && (
    <Stack gap={4}>
      <JobProgress job={dftJob} />
      <Group justify="flex-end"><CancelButton job={dftJob} /></Group>
    </Stack>
  );
  if (fromDft) {
    return (
      <Stack gap={0} mt="md">
        {sourceControl}
        <Grid gutter="lg" mt="md">
          <Grid.Col span={{ base: 12, lg: 5 }}>
            <Stack gap="sm">
              {mem.dft_source === "generate" && dft && (
                <Alert color="blue" p="xs"><Text size="xs">These DFT data were made with the fit's former "Generate with Quantum
                  ESPRESSO". Quantum ESPRESSO calculations are now a module of their own: DFT.</Text></Alert>
              )}
              <DftImport busy={!!busy || read.isPending}
                onImport={(run) => importDftRun(project.id, run.job_id).then((r) => {
                  qc.invalidateQueries({ queryKey: ["project", project.id] });
                  qc.invalidateQueries({ queryKey: ["me"] });
                  read.mutate({ code: r.code, files: r.files, seed: r.seed,
                    extra: { dft_source: "upload", imported_from: { project_id: run.project_id, job_id: run.job_id } } });
                })} />
              <ErrorBox error={read.error} />
              {progress}
              {dftJob?.error && <ErrorBox error={new Error(dftJob.error)} />}
            </Stack>
          </Grid.Col>
          <Grid.Col span={{ base: 12, lg: 7 }}>
            {dft ? <DftViews jobId={dftJob!.id} dft={dft} onNext={onNext} />
              : <Text c="dimmed" mt="md">The band structure and the lattice appear here once the run's data has been read.</Text>}
          </Grid.Col>
        </Grid>
      </Stack>
    );
  }

  return (
    <Stack gap={0} mt="md">
    {sourceControl}
    <Grid gutter="lg" mt="md">
      <Grid.Col span={{ base: 12, lg: 4 }}>
        <Stack gap="sm">
          {mem.imported_from && (
            <Alert color="blue" p="xs" data-testid="imported-from"><Text size="xs">These Quantum ESPRESSO files are copies from a
              run of your DFT project{" "}<Anchor component={Link} to={`/projects/${mem.imported_from.project_id}`} size="xs">(open it)</Anchor>.
            </Text></Alert>
          )}
          <Text size="sm" c="dimmed">
          {mem.code === "espresso"
              ? "Choose the Quantum ESPRESSO files of the bands run: the pw.x XML data file (required), its input file for the k-path labels, and optionally the SCF output (Fermi energy) and the projwfc.x projections."
              : "Choose the two VASP files of the band-structure run: vasprun.xml (LORBIT = 11 for orbital projections) and the line-mode KPOINTS file."}
            {" "}Upload them here or in Files below.
          </Text>
          {roles.filter((r) => !r.group).map(fileSelect)}
          {roles.some((r) => r.group) && (
            <Accordion variant="contained" chevronPosition="left" multiple data-testid="side-files"
              defaultValue={SIDE_GROUPS.filter((g) => roles.some((r) => r.group === g.value && mem.files[r.role])).map((g) => g.value)}>
              {SIDE_GROUPS.filter((g) => roles.some((r) => r.group === g.value)).map((g) => (
                <Accordion.Item key={g.value} value={g.value}>
                  <Accordion.Control><Text size="sm">{g.title} <Text span size="xs" c="dimmed">optional</Text></Text></Accordion.Control>
                  <Accordion.Panel>
                    <Stack gap="xs">
                      <Text size="xs" c="dimmed">{g.help}</Text>
                      {roles.filter((r) => r.group === g.value).map(fileSelect)}
                    </Stack>
                  </Accordion.Panel>
                </Accordion.Item>
              ))}
            </Accordion>
          )}
          <FileButton onChange={(fs) => fs.length && uploadAll(fs)} multiple>
            {(props) => <Button variant="default" size="xs" {...props} loading={uploading}>Upload DFT files…</Button>}
          </FileButton>
          <TextInput label="Seedname" description="Output files are called <seedname>_fit.json, <seedname>_hr.dat, …"
            value={mem.seed} onChange={(e) => update({ seed: e.currentTarget.value })} />
          <ErrorBox error={read.error} />
          <Button onClick={readNow} loading={read.isPending} disabled={!!missing.length || !mem.seed.trim() || !!busy}>
            {dft ? "Read the DFT data again" : "Read the DFT data"}
          </Button>
          {missing.length > 0 && <Text size="xs" c="dimmed">Choose the {missing.map((r) => r.label).join(" and ")} file first.</Text>}
          {progress}
          {dftJob?.error && <ErrorBox error={new Error(dftJob.error)} />}
          {dft && <SideDataInfo dft={dft} />}
        </Stack>
      </Grid.Col>
      <Grid.Col span={{ base: 12, lg: 8 }}>
        {dft ? <DftViews jobId={dftJob!.id} dft={dft} onNext={onNext} />
          : <Text c="dimmed" mt="md">The band structure and the lattice appear here once the DFT data has been read.</Text>}
      </Grid.Col>
    </Grid>
    </Stack>
  );
}

const SIDE_GROUPS = [
  { value: "spin", title: "Spin texture of the bands run",
    help: "bands.x of the bands run with lsigma(1:3) = .true., lsym = .false. and no_overlap = .true.: the filband file (energies) and its "
      + ".1, .2, .3 (⟨σx⟩, ⟨σy⟩, ⟨σz⟩). The fit can then weight the spin texture, and the report compares it. Spin-orbit or non-collinear runs only." },
  { value: "extra", title: "Off-path k-points",
    help: "A second pw.x bands run from the same SCF at k-points off the path (e.g. a coarse mesh of the zone): fitted with the path, and a "
      + "share of them held out to test the model where it was not fitted. Optionally its projwfc.x file and its bands.x spin texture." },
];

const spinLine = (s: SpinSummary) => `${s.kpoints} k-points × ${s.bands} bands, ${Math.round(100 * s.pairs_share)} % of the states in `
  + `degenerate pairs${s.max_norm_near_fermi == null ? "" : `, largest |⟨σ⟩| within 1 eV of E_F ${s.max_norm_near_fermi.toFixed(2)}`}`;

/** What the DFT step read besides the bands run: the spin texture and the off-path run, both checked against their bands. */
export function SideDataInfo({ dft }: { dft: DftResult }) {
  const vaspSpin = dft.meta.dft_code !== "espresso" && dft.meta.soc;
  if (!dft.spin && !dft.extra && !vaspSpin) return null;
  return (
    <Alert color="blue" p="xs" data-testid="side-data">
      <Stack gap={2}>
        {dft.spin && <Text size="xs"><b>Spin texture:</b> {spinLine(dft.spin)}; matches the bands run.</Text>}
        {vaspSpin && <Text size="xs"><b>Spin texture:</b> read from vasprun.xml when you switch it on in the set-up (a
          non-collinear run with LORBIT ≥ 10).</Text>}
        {dft.extra && <Text size="xs"><b>Off-path k-points:</b> {dft.extra.kpoints} k-points × {dft.extra.bands} bands
          {dft.extra.spin ? `; spin texture ${spinLine(dft.extra.spin)}` : ""}. Weight and held-out share are in the set-up.</Text>}
      </Stack>
    </Alert>
  );
}

/** The finished runs of the user's DFT projects, to import one (copies of its files, then read like uploads). */
function DftImport({ busy, onImport }: { busy: boolean; onImport: (run: DftRun) => Promise<void> }) {
  const runs = useQuery({ queryKey: ["dft-runs"], queryFn: dftRuns });
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const take = (run: DftRun) => {
    setPending(run.job_id); setError(null);
    onImport(run).catch(setError).finally(() => setPending(null));
  };
  const list = runs.data ?? [];
  return (
    <Stack gap="xs" data-testid="dft-import">
      <Text size="sm" c="dimmed">The band-structure runs of your DFT projects. Importing one copies its Quantum ESPRESSO files into
        this project and reads them, as if you had uploaded them.</Text>
      <ErrorBox error={runs.error ?? error} />
      {runs.isSuccess && list.length === 0 && (
        <Alert color="gray" p="xs"><Text size="sm">No finished DFT runs yet. Create a project of the kind "DFT (Quantum ESPRESSO)",
          run a calculation there, and import it here.</Text></Alert>
      )}
      {list.length > 0 && (
        <ScrollArea.Autosize mah={360}>
          <Table striped highlightOnHover fz="xs" verticalSpacing={4}>
            <Table.Thead><Table.Tr><Table.Th>DFT project</Table.Th><Table.Th>Material</Table.Th><Table.Th>Data</Table.Th>
              <Table.Th>Gap</Table.Th><Table.Th>Run</Table.Th><Table.Th /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {list.map((r) => (
                <Table.Tr key={r.job_id}>
                  <Table.Td>{r.project_name}</Table.Td>
                  <Table.Td>{[r.formula, r.recipe].filter(Boolean).join(" · ")}</Table.Td>
                  <Table.Td>{r.kpoints} k × {r.bands} bands{r.soc ? " · SOC" : ""}{r.magnetic ? " · magnetic" : ""}
                    {r.has_projection ? "" : " · no projections"}</Table.Td>
                  <Table.Td>{r.gap_eV == null ? "-" : `${r.gap_eV.toFixed(3)} eV`}</Table.Td>
                  <Table.Td>{r.created_at ? formatDate(r.created_at) : ""}</Table.Td>
                  <Table.Td><Button size="compact-xs" onClick={() => take(r)} loading={pending === r.job_id}
                    disabled={busy || (pending !== null && pending !== r.job_id)}>Import</Button></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </ScrollArea.Autosize>
      )}
    </Stack>
  );
}

/** The DFT data: its band structure, and the lattice it was calculated for. ``action`` replaces "Next: fit set-up"
 * (the DFT module puts "Use in SKFitter" there); ``lattice`` replaces SKFitter's lattice view (the DFT module's own);
 * ``extraTabs`` adds tabs after the bands (the DFT module's density of states). */
export function DftViews({ jobId, dft, onNext, action, lattice, extraTabs }: {
  jobId: string; dft: DftResult; onNext?: () => void; action?: ReactNode; lattice?: ReactNode;
  extraTabs?: { value: string; label: string; node: ReactNode }[];
}) {
  const [tab, setTab] = useState<string | null>("bands");
  return (
    <Stack gap="xs">
      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="bands">Band structure</Tabs.Tab>
          {extraTabs?.map((t) => <Tabs.Tab key={t.value} value={t.value}>{t.label}</Tabs.Tab>)}
          <Tabs.Tab value="lattice">Lattice structure</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="bands" pt="xs"><Bands jobId={jobId} dft={dft} /></Tabs.Panel>
        {extraTabs?.map((t) => <Tabs.Panel key={t.value} value={t.value} pt="xs">{t.node}</Tabs.Panel>)}
        <Tabs.Panel value="lattice" pt="xs">{lattice ?? <StructureTab jobId={jobId} />}</Tabs.Panel>
      </Tabs>
      <Group justify="flex-end">{action ?? (onNext && <Button onClick={onNext}>Next: fit set-up →</Button>)}</Group>
    </Stack>
  );
}

function Bands({ jobId, dft }: { jobId: string; dft: DftResult }) {
  const m = dft.meta;
  const [opts, setOpts] = useState({ color_by: m.has_projection ? "family" : "none", atoms: "All", orbital: "s", emin: -6, emax: 6, spin_view: "side" });
  const [debounced] = useDebouncedValue(opts, 250);
  const view = useQuery({ queryKey: ["sk-bands", jobId, debounced], queryFn: () => bandView({ job_id: jobId, ...debounced }),
    placeholderData: (p) => p });
  const fig = useMemo(() => (view.data ? bandFigure(view.data) : null), [view.data]);
  const orbitals = [...Object.keys(m.family_cols).map((f) => ({ value: f, label: `${f} (all)` })),
    ...m.orbital_names.filter((n) => !(n in m.family_cols)).map((n) => ({ value: n, label: n }))];
  const flags = [`E_F = ${m.efermi.toFixed(3)} eV`, `${m.nk} k-points`, `${m.nbands} bands`, m.soc ? "SOC" : "no SOC",
    m.magnetic ? "spin-polarised" : compensatedMagnet(m)
      ? `compensated magnet (up = down bands; ${momentsText(m, (m.sites ?? []).map((x) => x.symbol))})` : "spin-degenerate",
    m.has_projection ? "orbital projections" : "no projections"];
  const set = (p: Partial<typeof opts>) => setOpts((o) => ({ ...o, ...p }));
  // Freeze & attach (a class assignment): the server redraws the run's bands, plain or with one orbital's weight
  const oneSpin = m.magnetic && (opts.spin_view === "up" || opts.spin_view === "down");
  const freezeView = oneSpin ? `fig:dft_bands_${opts.spin_view}` : "fig:dft_bands";
  const coloured = m.has_projection && opts.color_by !== "none";
  const freezeOff = coloured && opts.color_by !== "orbital"
    ? "Freeze & attach: colour by a single orbital, or no colouring (blended colours are not frozen)"
    : coloured && m.magnetic && !oneSpin ? "Freeze & attach: a coloured plot one spin at a time" : undefined;
  const freezeState = {
    y_range: [opts.emin, opts.emax],
    ...(coloured ? { mode: "weights", group: `${opts.atoms} ${opts.orbital}` } : {}),
  };
  return (
    <Stack gap="xs">
      <Text size="sm">{[m.formula, m.spacegroup, dft.code_label, ...flags].join("  ·  ")}</Text>
      <Group gap="xs" align="flex-end" wrap="wrap">
        <Select size="xs" w={200} label="Colour by" data={COLOR_BY} value={opts.color_by} allowDeselect={false}
          disabled={!m.has_projection} onChange={(v) => v && set({ color_by: v })} />
        <Select size="xs" w={90} label="Atoms" data={["All", ...m.elements]} value={opts.atoms} allowDeselect={false}
          disabled={!m.has_projection || !["family", "orbital"].includes(opts.color_by)} onChange={(v) => v && set({ atoms: v })} />
        <Select size="xs" w={110} label="Orbital" data={orbitals} value={opts.orbital} allowDeselect={false}
          disabled={!m.has_projection || opts.color_by !== "orbital"} onChange={(v) => v && set({ orbital: v })} />
        {m.magnetic && <Select size="xs" w={140} label="Spin" data={SPIN} value={opts.spin_view} allowDeselect={false}
          onChange={(v) => v && set({ spin_view: v })} />}
        <NumberField size="xs" w={90} label="E min (eV)" value={opts.emin} step={0.5} min={-60} max={0}
          onChange={(v) => typeof v === "number" && set({ emin: v })} />
        <NumberField size="xs" w={90} label="E max (eV)" value={opts.emax} step={0.5} min={0} max={60}
          onChange={(v) => typeof v === "number" && set({ emax: v })} />
      </Group>
      <ErrorBox error={view.error} />
      {fig && <FreezeRun jobId={jobId}>
        <FreezablePlot viewId={freezeView} state={freezeState} disabled={freezeOff} data={fig.data} layout={fig.layout} height={460} />
      </FreezeRun>}
      {dft.warnings.map((w) => <Alert key={w} color="orange" p="xs"><Text size="xs">{w}</Text></Alert>)}
    </Stack>
  );
}
