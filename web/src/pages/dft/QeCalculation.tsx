// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's Quantum ESPRESSO calculation (running it is Advanced plan): choose a recipe (ready-made, from a
// structure file or a structure database, a recipe file, or pw.x inputs made with another tool), adjust it (main
// settings, the pseudopotential table prefilled from the server's library, or the whole recipe as YAML), see the
// server's checks, size and inputs, and run it. The result is
// shown with SKFitter's band and lattice views (``views``), and can go on to SKFitter.
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Accordion, Alert, Badge, Button, Card, Checkbox, Code, FileButton, Grid, Group, List, Loader, ScrollArea,
  SegmentedControl, Select, SimpleGrid, Stack, Table, Tabs, Text, TextInput, Textarea, Tooltip } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useDebouncedValue } from "@mantine/hooks";
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ErrorBox, notifyError, RequestAccessModal } from "../../components/Errors";
import { CancelButton, JobProgress } from "../../components/Jobs";
import { download, post, type Job, type ProjectDetail } from "../../lib/api";
import { MakeFigures } from "../../components/RunCard";
import { qeRuns, cutoffsFor, fmtEstimate, fmtPhononPlan, notesBySection, roughFromSeconds, getIn, groupIssues, pathLabels, pathPoints, qeCheck, qeImport, qeParse, qePseudos, qeTemplate,
  recipeProtocol, relaxModeOf, roughTime, fromRunParams, withRelax, type ScfMode, setIn, setPseudo, withDos, withSpinTexture, SPIN_TEXTURE_SPINS, SMEARINGS, speciesRows, SPIN_MODES, uniqueElements, useQeStatus, type DftMemory, type PseudoOption,
  type PhononPart, type QeIssue, type QeCheck, type QeSummary, type ScfLadder, type Recipe, type QeStatus, type QueueChoice, fmtQueueLoad } from "../../lib/qe";

import { HubbardPanel, MagnetismPanel, PathEditor } from "./PhysicsTools";
import { ScfPanel } from "./ScfTools";
import { DefectsPanel } from "./DefectTools";
import { RelaxationPanel } from "./RelaxTools";
import { SurfacesPanel } from "./SurfaceTools";
import { PhononsPanel } from "./Phonons";
import { BudgetLine } from "./RunResults";
import { ProtocolBar, UserPseudos } from "./Pseudopotentials";
import { AtomsTable, RecipeStructure, StructureImport } from "./StructureTools";
import { WrapChoice } from "../../components/WrapChoice";
type Source = "template" | "structure" | "database" | "file" | "pwx";

async function readText(f: File): Promise<string> {
  return await f.text();
}

export const QE_KIND = "dft.qe";
/** Jobs whose result is a DFT run: a Quantum ESPRESSO run, or an illustrative project's finished run copied in. */
export const RUN_KINDS = [QE_KIND, "dft.example"];

export function QeCalculation({ project, mem, update, remember, job, views }: {
  project: ProjectDetail; mem: DftMemory; update: (m: Partial<DftMemory>) => void; remember: (m: Partial<DftMemory>) => void;
  job: Job | undefined; views: ReactNode;
}) {
  const qc = useQueryClient();
  const status = useQeStatus();
  // a run from an earlier SCF uses that run's (relaxed) structure: a relaxation left in its recipe is dropped (P2)
  const [recipe, setRecipe] = useState<Recipe | null>(() => (mem.qe?.from_run && mem.qe.recipe?.relax != null
    ? withRelax(mem.qe.recipe, null) : mem.qe?.recipe ?? null));
  const [template, setTemplate] = useState<string | null>(mem.qe?.template ?? null);
  const [pristine, setPristine] = useState<boolean>(!!mem.qe?.template && !mem.qe?.changed);   // the ready-made recipe as it is
  const [source, setSource] = useState<Source>(mem.structure_file?.source ? "database" : mem.structure_file ? "structure" : mem.qe && !mem.qe.template ? "file" : "template");
  const [importIssues, setImportIssues] = useState<QeIssue[]>([]);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [askAccess, setAskAccess] = useState(false);
  const [fromRun, setFromRun] = useState<NonNullable<DftMemory["qe"]>["from_run"]>(mem.qe?.from_run ?? null);
  const [queuePick, setQueuePick] = useState<QueueChoice>("auto");
  const queueChoice: QueueChoice = status.data?.queue_choice ? queuePick : "auto";   // without the limit: Automatic

  const change = (r: Recipe) => { setRecipe(r); setPristine(false); };
  const load = (r: Recipe, tpl: string | null, issues: QeIssue[] = [], structureFile?: DftMemory["structure_file"]) => {
    // a run from an earlier SCF stays linked: the server's check says whether the new recipe still matches it (L5 02)
    setRecipe(r); setTemplate(tpl); setPristine(!!tpl); setImportIssues(issues); setLoadError(null);
    // a recipe taken from a source is kept in the project at once (edits are kept when it runs)
    remember({ qe: { recipe: r, template: tpl }, structure_file: structureFile });
  };

  const pickTemplate = useMutation({ mutationFn: (id: string) => qeTemplate(id), onSuccess: (t) => load(t.recipe, t.id),
    onError: setLoadError });
  const fromFile = async (f: File | null) => {
    if (!f) return;
    try {
      const text = await readText(f);
      const r = await qeParse(text, /\.json$/i.test(f.name) ? "json" : undefined);
      load(r.recipe, null);
    } catch (e) { setLoadError(e); }
  };

  // -- the server's checks (debounced): issues, size, the inputs, the recipe as YAML ---------------------------------
  const [debounced] = useDebouncedValue(recipe ? JSON.stringify(recipe) : "", 400);
  const fromKey = fromRun ? `${fromRun.job_id}:${fromRun.mode ?? "reuse"}` : "";
  const check = useQuery({
    queryKey: ["qe-check", debounced, project.id, fromKey, queueChoice],
    queryFn: () => qeCheck(JSON.parse(debounced), project.id, fromRun, queueChoice),
    enabled: !!debounced,
    placeholderData: (p) => p,
  });

  // the recipe no longer matches the earlier run's SCF (another structure, pseudopotentials, cutoffs, ...): said so, and
  // the run has its own SCF - never a quiet switch
  const fromOff = !!fromRun && check.data?.scf_from?.job_id === fromRun.job_id && check.data.scf_from.ok === false
    ? check.data.scf_from.message ?? "it differs" : null;
  const busy = !!job && RUN_KINDS.includes(job.kind) && (job.status === "queued" || job.status === "running");
  // the project's runs' seednames: a new run with the same one would save files under the same names
  const seeds = useQuery({ queryKey: ["qe-run-seeds", project.id, job?.id], queryFn: () => qeRuns(project.id), staleTime: 30_000 });
  const seedTaken = !busy && !!mem.seed.trim() && !!fromRun
    && (seeds.data ?? []).some((r) => r.seed === mem.seed.trim() && r.job_id !== job?.id);
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const run = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: QE_KIND, project_id: project.id,
      params: { ...(fromRun && !fromOff ? { recipe, seed: mem.seed, ...fromRunParams(fromRun) }
        : pristine && template ? { template, seed: mem.seed } : { recipe, seed: mem.seed }),
        ...(queueChoice !== "auto" ? { queue: queueChoice } : {}) } }),
    onSuccess: (j) => {
      remember({ job: j.id, qe: { recipe: recipe!, template, changed: !pristine, from_run: fromOff ? null : fromRun } });
      qc.invalidateQueries({ queryKey: ["project", project.id] });
      qc.invalidateQueries({ queryKey: ["qe-status"] });
    },
  });

  // the queue counts on this page follow the user's own QE job
  useEffect(() => { qc.invalidateQueries({ queryKey: ["qe-status"] }); }, [job?.status, qc]);
  const st = status.data;
  const qeResult = job && RUN_KINDS.includes(job.kind) && job.status === "succeeded" ? job.result : null;
  const noHours = !!st?.budget && st.budget.left <= 0;
  const canRun = !!st?.available && !!st?.allowed && !!check.data?.ok && !!recipe && !!mem.seed.trim() && !busy
    && !check.isFetching && !noHours;

  return (
    <Stack gap="md" mt="md">
      {st && !st.available && (
        <Alert color="gray" title="Not available on this server">Quantum ESPRESSO is not installed on this server yet. You can still
          prepare and check a recipe here.</Alert>
      )}
      {st && st.library.files === 0 && (
        <Alert color="orange" title="No pseudopotentials on this server yet" data-testid="qe-no-library">
          The pseudopotential library of this server is empty, so no recipe can run or be fully checked. An administrator
          adds the UPF files, e.g. with <Code>python3 tools/qe_pseudo/collect_pseudos.py --download</Code> (or
          <Code> --from</Code> folders that hold them) - see docs/QE_SERVER.md, "Pseudopotentials".
        </Alert>
      )}
      {st && st.available && !st.allowed && (
        <Alert color="orange" title="Advanced plan">
          <Stack gap="xs">
            <Text size="sm">Running Quantum ESPRESSO is part of the Advanced plan. You can prepare and check a recipe here;
              the checks use your current plan's limits.</Text>
            <Group><Button size="xs" variant="light" onClick={() => setAskAccess(true)}>Request access</Button></Group>
          </Stack>
        </Alert>
      )}
      <RequestAccessModal limitKey="dft.qe_run" opened={askAccess} onClose={() => setAskAccess(false)} />

      <Card withBorder>
        <Grid gutter="lg">
          <Grid.Col span={{ base: 12, lg: 5 }}>
            <Stack gap="sm">
              <Text fw={600}>1. The recipe</Text>
              <WrapChoice value={source} onChange={(v) => setSource(v as Source)} aria-label="Where the recipe comes from" data={[
                { value: "template", label: "Ready-made" }, { value: "structure", label: "Structure file" },
                { value: "database", label: "Database" }, { value: "file", label: "Recipe file" }, { value: "pwx", label: "pw.x inputs" }]} />
              {source === "template" && (
                <Select label="Ready-made recipe" searchable
                  placeholder={template && !pristine ? `${st?.templates.find((t) => t.id === template)?.name ?? template} (changed)` : "Choose a material"}
                  data={(st?.templates ?? []).map((t) => ({ value: t.id, label: t.name }))}
                  value={template && pristine ? template : null} onChange={(v) => v && pickTemplate.mutate(v)}
                  description={st?.templates.find((t) => t.id === template)?.description} />
              )}
              {source === "file" && (
                <Stack gap={4}>
                  <Text size="xs" c="dimmed">A recipe file (.yaml or .json, see the guide "Quantum ESPRESSO recipes"). Download
                    a ready-made one from the Recipe tab to start from it.</Text>
                  <FileButton onChange={fromFile} accept=".yaml,.yml,.json">
                    {(props) => <Button size="xs" variant="default" {...props}>Open a recipe file…</Button>}
                  </FileButton>
                </Stack>
              )}
              {source === "pwx" && <PwxImport onLoad={(r, issues) => load(r, null, issues)} onError={setLoadError} />}
              {(source === "structure" || source === "database") && (
                <StructureImport key={source} mode={source === "database" ? "database" : "file"} projectId={project.id}
                  protocol={recipeProtocol(recipe)}
                  saved={(source === "database") === !!mem.structure_file?.source ? mem.structure_file : undefined}
                  onLoad={(r, f) => load(r, null, [], f)} onError={setLoadError} />
              )}
              <ErrorBox error={loadError ?? pickTemplate.error} />
              {importIssues.filter((i) => i.level !== "note").length > 0 && (
                <Alert color="yellow" p="xs" title="Imported - please check">
                  <List size="xs">{importIssues.filter((i) => i.level !== "note").map((i, k) => <List.Item key={k}>{i.message}</List.Item>)}</List>
                </Alert>
              )}
              {recipe && <Settings recipe={recipe} onChange={change} />}
            </Stack>
          </Grid.Col>
          <Grid.Col span={{ base: 12, lg: 7 }}>
            {recipe ? (
              <Stack gap="sm">
                <Text fw={600}>2. Pseudopotentials</Text>
                <ProtocolBar recipe={recipe} status={st} onChange={change} />
                <PseudoTable recipe={recipe} onChange={change} projectId={project.id} />
                <UserPseudos projectId={project.id} />
                <CheckTabs recipe={recipe} check={check} nprocs={st?.nprocs ?? 1} onYaml={change} projectId={project.id}
                  scfFrom={fromRun ? fromRun.mode ?? "reuse" : null} pending={JSON.stringify(recipe) !== debounced} />
              </Stack>
            ) : (
              <Text c="dimmed" mt="xl">Choose a ready-made recipe, open a recipe file, or import pw.x inputs to start.</Text>
            )}
          </Grid.Col>
        </Grid>
      </Card>

      <Grid gutter="lg">
        <Grid.Col span={{ base: 12, lg: 4 }}>
          <Stack gap="sm">
            <Text fw={600}>3. Run</Text>
            <TextInput label="Seedname" description="The result files are called <seedname>_qe_bands.xml, …"
              value={mem.seed} onChange={(e) => update({ seed: e.currentTarget.value })} data-testid="qe-seed"
              error={seedTaken ? "Another run of this project has this seedname: its files would get the same names - "
                + "choose another (e.g. a _bands2 ending)" : undefined} />
            {fromRun && (
              <Alert color="grape" p="xs" data-testid="qe-from-scf">
                <SegmentedControl size="xs" fullWidth mb={6} value={fromRun.mode ?? "reuse"} data-testid="qe-scf-mode"
                  data={[{ value: "reuse", label: "Use its density (no SCF)" }, { value: "continue", label: "Continue its SCF" }]}
                  onChange={(m) => {
                    const next = { ...fromRun, mode: m as ScfMode };
                    setFromRun(next);
                    if (recipe) remember({ qe: { recipe, template, changed: !pristine, from_run: next } });
                  }} />
                {fromRun.mode === "continue"
                  ? <Text size="sm">The SCF of <b>{fromRun.seed ?? fromRun.job_id}</b> runs again, starting from its charge density
                    (pw.x startingpot 'file'), then the bands as usual; this run keeps its own density. You may change conv_thr and the
                    other electrons' settings, the number of bands, the SCF k-mesh and the forces / stress switches - the structure,
                    pseudopotentials, cutoffs, spin, U and occupations stay as they were (the server checks).</Text>
                  : <Text size="sm">Runs start from the SCF of <b>{fromRun.seed ?? fromRun.job_id}</b>: no SCF again. Change only the band
                    path, bands, diagonalisation, DOS or projections - the structure, pseudopotentials, cutoffs, spin and U must stay
                    as they were (the server checks).</Text>}
                {fromOff && <Text size="sm" c="red.8" fw={500} mt={4} data-testid="qe-from-scf-off">
                  This recipe no longer matches run {fromRun.seed ?? fromRun.job_id}; {fromRun.mode === "continue" ? "continuing is off"
                    : "using its density is off"}: Run starts with its own SCF. ({fromOff})</Text>}
                {recipe?.relax != null && <Group gap="xs" mt={4} data-testid="qe-from-scf-relax">
                  <Text size="sm" c="red.8">This recipe relaxes the atoms: a run from an earlier SCF cannot (it uses that run's structure).</Text>
                  <Button size="compact-xs" color="red" variant="light" onClick={() => change(withRelax(recipe, null))}>Remove the relaxation</Button>
                </Group>}
                {fromRun.converged === false && (fromRun.mode === "continue"
                  ? <Text size="sm" c="dimmed" mt={4} data-testid="qe-from-scf-unconverged">That SCF had not converged (estimated accuracy
                    {" "}{fromRun.accuracy_Ry != null ? `${fromRun.accuracy_Ry.toExponential(1)} Ry` : "?"}): this run finishes it.</Text>
                  : <Text size="sm" c="orange.8" mt={4} data-testid="qe-from-scf-unconverged">
                  That SCF did not converge: pw.x stopped it at an estimated accuracy of {fromRun.accuracy_Ry != null
                    ? `${fromRun.accuracy_Ry.toExponential(1)} Ry` : "?"} and kept its density. Bands from it are usually fine
                  when that is below about 1e-5 Ry (or continue its SCF to finish it); the run will say so in its warnings.</Text>)}
                <Group justify="flex-end" mt={4}>
                  <Button size="compact-xs" variant="subtle" onClick={() => {
                    setFromRun(null);
                    if (recipe) remember({ qe: { recipe, template, changed: !pristine, from_run: null } });
                  }}>Run with its own SCF</Button>
                </Group>
              </Alert>
            )}
            {st?.queue_choice && <QueuePicker value={queuePick} onChange={setQueuePick} loads={st.queues} />}
            <ErrorBox error={run.error} />
            <Tooltip disabled={canRun || busy} label={!st?.allowed ? "Part of the Advanced plan" : noHours ? "No Quantum ESPRESSO hours left this month"
              : !check.data?.ok ? "Fix the errors of the recipe first" : ""}>
              <Button onClick={() => run.mutate()} loading={run.isPending} disabled={!canRun || !!runNote} title={runNote ?? undefined} data-testid="qe-run">
                {qeResult ? "Run Quantum ESPRESSO again" : "Run Quantum ESPRESSO"}
              </Button>
            </Tooltip>
            {st?.allowed && <BudgetLine budget={st.budget} />}
            {st && st.queue.queued + st.queue.running > 0 && !busy && (
              <Text size="xs" c="dimmed">Quantum ESPRESSO runs one calculation at a time: {st.queue.running} running,
                {" "}{st.queue.queued} waiting.</Text>
            )}
            {job && busy && (
              <Stack gap={4}>
                <JobProgress job={job} />
                <Group justify="flex-end"><CancelButton job={job} /></Group>
              </Stack>
            )}
            {job && RUN_KINDS.includes(job.kind) && job.error && <ErrorBox error={new Error(job.error)} />}
            {qeResult && <QeSummaryCard summary={qeResult.qe as QeSummary} files={qeResult.qe_files as Record<string, string>}
              seed={String(qeResult.seed ?? mem.seed)} figures={qeResult.figures_file as string | null | undefined} job={job}
              part={qeResult.phonon_part as PhononPart | undefined} stopped={qeResult.phonons_stopped as string | undefined}
              cache={(qeResult.dft as { cache_file?: string } | undefined)?.cache_file ?? null} />}
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, lg: 8 }}>
          {views ?? <Text c="dimmed" mt="md">The band structure and the lattice appear here once Quantum ESPRESSO has run.</Text>}
        </Grid.Col>
      </Grid>
    </Stack>
  );
}

/** pw.x inputs made with another tool: the SCF input, and the bands input for the k-path. */
function PwxImport({ onLoad, onError }: { onLoad: (r: Recipe, issues: QeIssue[]) => void; onError: (e: unknown) => void }) {
  const [scf, setScf] = useState<File | null>(null);
  const [bands, setBands] = useState<File | null>(null);
  const m = useMutation({
    mutationFn: async () => qeImport(await readText(scf!), bands ? await readText(bands) : null, scf!.name.replace(/\.[^.]*$/, "")),
    onSuccess: (r) => onLoad(r.recipe, r.issues), onError,
  });
  return (
    <Stack gap={6}>
      <Text size="xs" c="dimmed">Inputs written by Materials Cloud's Quantum ESPRESSO input generator, BURAI, PWgui, ASE, … The
        SCF input gives the material and the settings, the bands input the k-path. The bands and projection steps are then made here.</Text>
      <Group gap="xs">
        <FileButton onChange={setScf}>{(p) => <Button size="xs" variant="default" {...p}>SCF input…</Button>}</FileButton>
        <Text size="xs">{scf?.name ?? "none"}</Text>
      </Group>
      <Group gap="xs">
        <FileButton onChange={setBands}>{(p) => <Button size="xs" variant="default" {...p}>Bands input (optional)…</Button>}</FileButton>
        <Text size="xs">{bands?.name ?? "none"}</Text>
      </Group>
      <Group><Button size="xs" disabled={!scf} loading={m.isPending} onClick={() => m.mutate()}>Import</Button></Group>
    </Stack>
  );
}

const num = (v: unknown) => (typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" && !Number.isNaN(Number(v.replace(/d/i, "e"))) ? Number(v.replace(/d/i, "e")) : undefined);

/** The main settings of a recipe as a form (everything else: the YAML tab). */
function Settings({ recipe, onChange }: { recipe: Recipe; onChange: (r: Recipe) => void }) {
  const set = (path: (string | number)[], v: unknown) => onChange(setIn(recipe, path, v));
  const occ = recipe.occupations ?? {};
  const kind = typeof occ === "string" ? occ : occ.kind ?? "smearing";
  const kmesh: number[] | undefined = getIn(recipe, ["scf", "kmesh"]);
  const nbnd = getIn(recipe, ["bands", "nbnd"]);
  const lat = recipe.structure?.lattice ?? {};
  const rows = speciesRows(recipe);
  return (
    <Stack gap="xs" data-testid="qe-settings">
      <TextInput size="xs" label="Name" value={recipe.name ?? ""} onChange={(e) => set(["name"], e.currentTarget.value)} />
      <Text size="xs" c="dimmed">
        Structure: {Array.isArray(lat.vectors) ? `lattice vectors of ${lat.vectors.map((v: number[]) => Math.hypot(...v).toFixed(3)).join(", ")} Å`
          : <>ibrav {String(lat.ibrav ?? "?")}{lat.a ? `, a = ${lat.a} Å` : lat.celldm?.[1] ? `, celldm(1) = ${lat.celldm[1]} bohr` : ""}
            {lat.c ? `, c = ${lat.c} Å` : ""}</>} · {(recipe.structure?.atoms ?? []).length} atoms ({rows.map((r) => `${r.count} ${r.label}`).join(", ")})
        {" "}· k-path {pathLabels(recipe)} ({pathPoints(recipe)} points). The atoms are in the Structure tab, moments in Magnetism, the path in Band path.
      </Text>
      <Select size="xs" label="Spin" data={SPIN_MODES} value={recipe.spin ?? "none"} allowDeselect={false}
        onChange={(v) => v && set(["spin"], v)} />
      <SimpleGrid cols={2} spacing="xs">
        <NumberField size="xs" label="ecutwfc (Ry)" value={num(getIn(recipe, ["cutoffs", "ecutwfc"])) ?? ""} min={10} step={5}
          onChange={(v) => set(["cutoffs", "ecutwfc"], typeof v === "number" ? v : undefined)} />
        <NumberField size="xs" label="ecutrho (Ry)" value={num(getIn(recipe, ["cutoffs", "ecutrho"])) ?? ""} min={40} step={40}
          onChange={(v) => set(["cutoffs", "ecutrho"], typeof v === "number" ? v : undefined)} />
      </SimpleGrid>
      <SimpleGrid cols={3} spacing="xs">
        <Select size="xs" label="Occupations" data={[{ value: "smearing", label: "Smearing" }, { value: "fixed", label: "Fixed" }]}
          value={kind} allowDeselect={false}
          onChange={(v) => v && set(["occupations"], v === "fixed" ? { kind: "fixed" } : { kind: "smearing", smearing: "mv", degauss: 0.01 })} />
        {kind === "smearing" && <>
          <Select size="xs" label="Smearing" data={SMEARINGS} value={occ.smearing ?? "mv"} allowDeselect={false}
            onChange={(v) => v && set(["occupations", "smearing"], v)} />
          <NumberField size="xs" label="degauss (Ry)" value={num(occ.degauss) ?? ""} min={0.0001} step={0.005} decimalScale={4}
            onChange={(v) => set(["occupations", "degauss"], typeof v === "number" ? v : undefined)} />
        </>}
      </SimpleGrid>
      <Group gap="xs" align="flex-end">
        <Checkbox size="xs" label="SCF k-mesh from the spacing" checked={!kmesh}
          onChange={(e) => set(["scf", "kmesh"], e.currentTarget.checked ? undefined : [8, 8, 8])} />
      </Group>
      {kmesh && (
        <SimpleGrid cols={3} spacing="xs">
          {[0, 1, 2].map((i) => (
            <NumberField key={i} size="xs" label={`k${i + 1}`} value={kmesh[i]} min={1} max={64}
              onChange={(v) => typeof v === "number" && set(["scf", "kmesh"], kmesh.map((x, j) => (j === i ? v : x)))} />
          ))}
        </SimpleGrid>
      )}
      <Group gap="xs" align="flex-end">
        <Checkbox size="xs" label="Density of states (an extra pw.x run on a dense k-mesh, then projwfc.x)" checked={!!recipe.dos}
          onChange={(e) => onChange(withDos(recipe, e.currentTarget.checked))} data-testid="dos-switch" />
        <Tooltip disabled={SPIN_TEXTURE_SPINS.includes(String(recipe.spin))}
          label="Needs spin-orbit coupling or non-collinear spins: a collinear run's bands are spin up or down">
          <Checkbox size="xs" label="Spin texture (bands.x: ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ of every state along the path)"
            checked={!!recipe.spin_texture} disabled={!SPIN_TEXTURE_SPINS.includes(String(recipe.spin)) && !recipe.spin_texture}
            onChange={(e) => onChange(withSpinTexture(recipe, e.currentTarget.checked))} data-testid="spin-texture-switch" />
        </Tooltip>
        {recipe.dos && !getIn(recipe, ["dos", "kmesh"]) && (
          <NumberField size="xs" w={150} label="DOS k-spacing (1/Å)" value={num(getIn(recipe, ["dos", "kspacing"])) ?? 0.1}
            min={0.02} max={0.5} step={0.02} decimalScale={3}
            onChange={(v) => typeof v === "number" && onChange(withDos(recipe, true, v))} />
        )}
      </Group>
      <SimpleGrid cols={2} spacing="xs">
        <NumberField size="xs" label="Bands (nbnd)" description={nbnd == null || nbnd === "auto" ? "auto" : undefined}
          value={typeof nbnd === "number" ? nbnd : ""} min={1} onChange={(v) => set(["bands", "nbnd"], typeof v === "number" ? v : "auto")} />
        <Text size="xs" c="dimmed" mt={22}>conv_thr, mixing and the convergence ladder: the SCF tab.</Text>
      </SimpleGrid>
    </Stack>
  );
}

/** One row per species: the file, chosen from the library's options (recommended first). */
function PseudoTable({ recipe, onChange, projectId }: { recipe: Recipe; onChange: (r: Recipe) => void; projectId?: string }) {
  const rows = speciesRows(recipe);
  const elements = uniqueElements(rows);
  const spin = recipe.spin ?? "none";
  const library = recipeProtocol(recipe)?.library ?? null;
  const table = useQuery({ queryKey: ["qe-pseudos", elements.join(","), spin, library, projectId],
    queryFn: () => qePseudos(elements, spin, library, projectId), enabled: elements.length > 0, staleTime: 60_000 });
  const options = table.data?.options ?? {};
  const chosen = rows.map((r) => (options[r.element] ?? []).find((o) => o.file === r.pseudo)).filter(Boolean) as PseudoOption[];
  const cut = cutoffsFor(chosen);
  const useRecommended = () => {
    let r = recipe;
    for (const row of rows) {
      const best = (options[row.element] ?? [])[0];
      if (best) r = setPseudo(r, row.label, best.file);
    }
    const c = cutoffsFor(rows.map((row) => (options[row.element] ?? [])[0]).filter(Boolean) as PseudoOption[]);
    if (c) r = setIn(setIn(r, ["cutoffs", "ecutwfc"], c.ecutwfc), ["cutoffs", "ecutrho"], c.ecutrho);
    onChange(r);
  };
  return (
    <Stack gap={6} data-testid="qe-pseudos">
      <ErrorBox error={table.error} />
      <Table.ScrollContainer minWidth={620}>
      <Table withTableBorder verticalSpacing={4} fz="xs">
        <Table.Thead><Table.Tr><Table.Th>Species</Table.Th><Table.Th>Pseudopotential</Table.Th><Table.Th>What it is</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {rows.map((r) => {
            const opts = options[r.element] ?? [];
            const cur = opts.find((o) => o.file === r.pseudo);
            const data = opts.map((o) => ({ value: o.file, label: `${o.recommended ? "★ " : ""}${o.file}` }));
            if (r.pseudo && !cur) data.unshift({ value: r.pseudo, label: `${r.pseudo} (not in the library)` });
            return (
              <Table.Tr key={r.label}>
                <Table.Td><b>{r.label}</b> <Text span c="dimmed" size="xs">× {r.count}</Text></Table.Td>
                <Table.Td miw={240}>
                  <Select key={`${r.label}:${cur ? cur.file : "-"}:${opts.length}`}       // remount when the choices arrive
                    size="xs" data={data} value={r.pseudo || null} allowDeselect={false} searchable
                    placeholder={opts.length ? "Choose a file" : "no file for this element"} aria-label={`Pseudopotential of ${r.label}`}
                    onChange={(v) => v && onChange(setPseudo(recipe, r.label, v))} />
                </Table.Td>
                <Table.Td>
                  {cur ? (
                    <Text size="xs">{cur.source} · {cur.pseudo_type} · {cur.relativistic || "?"}-relativistic · {cur.functional}
                      {cur.z_valence != null ? ` · Z = ${cur.z_valence}` : ""} · {cur.orbitals || "no wavefunctions"}
                      {cur.ecutwfc ? ` · suggests ${cur.ecutwfc}/${cur.ecutrho} Ry` : ""}
                      {cur.notes.length > 0 && <Text span c="orange" size="xs"> · {cur.notes.join("; ")}</Text>}</Text>
                  ) : <Text size="xs" c="red">{opts.length ? "not in the library - choose one" : `no ${r.element} file in the library`}</Text>}
                </Table.Td>
              </Table.Tr>
            );
          })}
        </Table.Tbody>
      </Table>
      </Table.ScrollContainer>
      <Group gap="xs">
        <Button size="xs" variant="light" onClick={useRecommended} disabled={!table.data}>Use the recommended files and cutoffs</Button>
        {cut && <Button size="xs" variant="subtle" onClick={() => onChange(setIn(setIn(recipe, ["cutoffs", "ecutwfc"], cut.ecutwfc), ["cutoffs", "ecutrho"], cut.ecutrho))}>
          Cutoffs for these files: {cut.ecutwfc} / {cut.ecutrho} Ry</Button>}
      </Group>
    </Stack>
  );
}

function IssueList({ issues, color }: { issues: QeIssue[]; color: string }) {
  if (!issues.length) return null;
  return (
    <List size="xs" spacing={2} c={color}>
      {issues.map((i, k) => <List.Item key={k}><Code fz="xs">{i.where}</Code> {i.message}</List.Item>)}
    </List>
  );
}

/** The server's checks, the recipe as YAML (editable), and the three inputs. */
/** The Run section's Queue (1.0.1): Automatic / Main / Small, with each queue's load. Shown only when the user may
 * choose (status.queue_choice); Small is refused by the Check when the run needs more memory than it has. */
export function QueuePicker({ value, onChange, loads }: { value: QueueChoice; onChange: (v: QueueChoice) => void;
  loads?: QeStatus["queues"] }) {
  return (
    <Group gap="sm" align="center" data-testid="qe-queue-choice">
      <Text size="sm">Queue</Text>
      <SegmentedControl size="xs" value={value} onChange={(v) => onChange(v as QueueChoice)} aria-label="Queue" data={[
        { value: "auto", label: "Automatic" }, { value: "main", label: "Main" },
        ...(loads?.small !== null ? [{ value: "small", label: "Small" }] : [])]} />
      {loads && <Text size="xs" c="dimmed" data-testid="qe-queue-loads">Main: {fmtQueueLoad(loads.main)}
        {loads.small ? ` · Small: ${fmtQueueLoad(loads.small)}` : ""}</Text>}
    </Group>
  );
}

function CheckTabs({ recipe, check, nprocs, onYaml, projectId, scfFrom, pending }: {
  recipe: Recipe; check: UseQueryResult<QeCheck>; nprocs: number; onYaml: (r: Recipe) => void; projectId?: string; scfFrom?: ScfMode | null;
  /** The recipe changed and the Check has not run on it yet (the debounce). */
  pending?: boolean;
}) {
  const [tab, setTab] = useState<string | null>("checks");
  const c = check.data;
  const g = groupIssues(c?.issues ?? []);
  // the YAML text: follows the recipe, until the user edits it; edits are parsed by the server and then applied
  const [text, setText] = useState<string>("");
  const editing = useRef(false);
  useEffect(() => { if (!editing.current && c?.yaml) setText(c.yaml); }, [c?.yaml]);
  const [draft] = useDebouncedValue(text, 700);
  const [yamlError, setYamlError] = useState<string>("");
  useEffect(() => {
    if (!editing.current || !draft) return;
    qeParse(draft, "yaml").then((r) => {
      setYamlError("");
      if (JSON.stringify(r.recipe) !== JSON.stringify(recipe)) onYaml(r.recipe);
      editing.current = false;
    }).catch((e) => setYamlError(e instanceof Error ? e.message : String(e)));
  }, [draft]);
  const saveYaml = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/yaml" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${(recipe.name || "recipe").replace(/[^A-Za-z0-9_.-]+/g, "_")}.yaml`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };
  const time = roughTime(c?.estimate ?? null, nprocs);
  return (
    <Tabs value={tab} onChange={setTab} keepMounted={false}>
      <Tabs.List>
        <Tabs.Tab value="checks" rightSection={c && <Badge size="xs" color={g.error.length ? "red" : g.warning.length ? "orange" : "teal"}>
          {g.error.length ? `${g.error.length} error${g.error.length > 1 ? "s" : ""}` : g.warning.length ? g.warning.length : "ok"}</Badge>}>Checks</Tabs.Tab>
        <Tabs.Tab value="structure">Structure</Tabs.Tab>
        <Tabs.Tab value="magnetism">Magnetism</Tabs.Tab>
        <Tabs.Tab value="hubbard">DFT+U</Tabs.Tab>
        <Tabs.Tab value="scf" rightSection={recipe.convergence ? <Badge size="xs" color="gray">ladder</Badge> : undefined}>SCF</Tabs.Tab>
        <Tabs.Tab value="relaxation" rightSection={relaxModeOf(recipe) !== "off"
          ? <Badge size="xs" color="gray">{relaxModeOf(recipe)}</Badge> : undefined}>Relaxation</Tabs.Tab>
        <Tabs.Tab value="path">Band path</Tabs.Tab>
        <Tabs.Tab value="phonons" rightSection={recipe.phonons != null && recipe.phonons !== false
          ? <Badge size="xs" color="violet">{c?.phonons?.q_irreducible != null ? `${c.phonons.q_irreducible} q` : "on"}</Badge> : undefined}>Phonons</Tabs.Tab>
        <Tabs.Tab value="defects" rightSection={recipe.defect ? <Badge size="xs" color="grape">{String(recipe.defect.label ?? "")}</Badge>
          : undefined}>Defects</Tabs.Tab>
        <Tabs.Tab value="surfaces" rightSection={recipe.surface ? <Badge size="xs" color="cyan">{String(recipe.surface.kind ?? "")}</Badge>
          : undefined}>Surfaces</Tabs.Tab>
        <Tabs.Tab value="yaml">Recipe (YAML)</Tabs.Tab>
        <Tabs.Tab value="inputs" disabled={!c?.inputs}>Inputs</Tabs.Tab>
      </Tabs.List>
      <Tabs.Panel value="checks" pt="xs">
        <Stack gap="xs" data-testid="qe-checks">
          <Group gap={6} data-testid="qe-check-state">
            {check.isFetching || pending ? <><Loader size={12} /><Text size="xs" c="dimmed">checking…</Text></>
              : check.dataUpdatedAt ? <Text size="xs" c="dimmed">Checked at {new Date(check.dataUpdatedAt).toLocaleTimeString()} - the
                checks run by themselves after each change.</Text> : null}
          </Group>
          <ErrorBox error={check.error} />
          {c && g.error.length > 0 && <Alert color="red" p="xs" title="Errors - the recipe cannot run"><IssueList issues={g.error} color="red.9" /></Alert>}
          {c && g.warning.length > 0 && <Alert color="orange" p="xs" title="Warnings - it runs, but check these"><IssueList issues={g.warning} color="orange.9" /></Alert>}
          {c?.ok && c.estimate && (
            <Text size="xs" data-testid="qe-size">Size: {fmtEstimate(c.estimate)}
              {c.phonons ? `; phonons: ${fmtPhononPlan(c.phonons)}` : ""}
              {c.lane ? ` · ${c.lane.label}${c.lane.chosen ? " (chosen)" : ""}, ${c.lane.nprocs} process${c.lane.nprocs > 1 ? "es" : ""}${c.lane.seconds != null
                ? ` · run time ${roughFromSeconds(c.lane.seconds)}${(c.lane.parts ?? 1) > 1 ? ` in all (${c.lane.parts} jobs)` : ""}` : ""}`
                : time ? ` · run time ${time} on ${nprocs} process${nprocs > 1 ? "es" : ""}` : ""}.
              {" "}The Slater-Koster fit gets {c.expected_outputs?.join(", ")}.</Text>
          )}
          {c && g.note.length > 0 && (
            <Accordion variant="default" chevronPosition="left">
              <Accordion.Item value="notes">
                <Accordion.Control><Text size="xs">Notes on this recipe ({g.note.length})</Text></Accordion.Control>
                <Accordion.Panel>
                  <Stack gap={6} data-testid="qe-notes">
                    {notesBySection(g.note).map((sec) => (
                      <Stack key={sec.section} gap={2}>
                        <Text size="xs" fw={600}>{sec.section}</Text>
                        <IssueList issues={sec.notes} color="dimmed" />
                      </Stack>
                    ))}
                  </Stack>
                </Accordion.Panel>
              </Accordion.Item>
            </Accordion>
          )}
        </Stack>
      </Tabs.Panel>
      <Tabs.Panel value="structure" pt="xs">
        <Stack gap="sm">
          <RecipeStructure recipe={recipe} />
          <AtomsTable recipe={recipe} onChange={onYaml} />
        </Stack>
      </Tabs.Panel>
      <Tabs.Panel value="magnetism" pt="xs"><MagnetismPanel recipe={recipe} onChange={onYaml} /></Tabs.Panel>
      <Tabs.Panel value="hubbard" pt="xs"><HubbardPanel recipe={recipe} onChange={onYaml} /></Tabs.Panel>
      <Tabs.Panel value="scf" pt="xs"><ScfPanel recipe={recipe} onChange={onYaml} /></Tabs.Panel>
      <Tabs.Panel value="relaxation" pt="xs"><RelaxationPanel recipe={recipe} onChange={onYaml} scfFrom={scfFrom} /></Tabs.Panel>
      <Tabs.Panel value="path" pt="xs"><PathEditor recipe={recipe} onChange={onYaml} /></Tabs.Panel>
      <Tabs.Panel value="phonons" pt="xs"><PhononsPanel recipe={recipe} onChange={onYaml} plan={c?.phonons} issues={c?.issues} /></Tabs.Panel>
      <Tabs.Panel value="defects" pt="xs"><DefectsPanel recipe={recipe} onChange={onYaml} projectId={projectId} /></Tabs.Panel>
      <Tabs.Panel value="surfaces" pt="xs"><SurfacesPanel recipe={recipe} onChange={onYaml} projectId={projectId} /></Tabs.Panel>
      <Tabs.Panel value="yaml" pt="xs">
        <Stack gap={4}>
          <Textarea value={text} autosize minRows={12} maxRows={28} spellCheck={false} aria-label="Recipe (YAML)"
            styles={{ input: { fontFamily: "var(--mantine-font-family-monospace)", fontSize: 12 } }}
            onChange={(e) => { editing.current = true; setText(e.currentTarget.value); }} />
          {yamlError && <Text size="xs" c="red">{yamlError}</Text>}
          <Group justify="space-between">
            <Text size="xs" c="dimmed">Edit anything here (structure, path, expert settings); the form and the checks follow.</Text>
            <Button size="xs" variant="default" onClick={saveYaml}>Download recipe</Button>
          </Group>
        </Stack>
      </Tabs.Panel>
      <Tabs.Panel value="inputs" pt="xs">
        <Stack gap="xs">
          {Object.entries(c?.inputs ?? {}).map(([name, body]) => (
            <Stack key={name} gap={2}>
              <Text size="xs" fw={600}>{name}</Text>
              <ScrollArea.Autosize mah={260}><Code block fz="xs">{body}</Code></ScrollArea.Autosize>
            </Stack>
          ))}
          <Text size="xs" c="dimmed">prefix, outdir and pseudo_dir are set by the server when it runs.</Text>
        </Stack>
      </Tabs.Panel>
    </Tabs>
  );
}

/** Every step of a run as the summary names it (prayoga_dft.qe_run's steps, in the order they ran). */
const STEP_LABELS: Record<string, string> = { relax: "relaxation", scf: "SCF", moments: "moments", potential: "potential (pp.x)",
  phonons: "phonons (ph.x)", supercells: "displaced supercells (pw.x)", q2r: "q2r.x", matdyn: "matdyn.x", matdyn_dos: "phonon DOS (matdyn.x)", bands: "bands",
  spin: "spin texture (bands.x)", projwfc: "projections", dos: "density of states (nscf)", dos_projwfc: "DOS projections" };

/** The files a run keeps in the project, by their result key: the name each has there. */
export function runFileName(key: string, seed: string): string {
  if (key.startsWith("matdyn.")) return `${seed}${key.slice("matdyn".length)}`;
  if (key === "qe_density.zip") return `${seed}_qe_density.zip`;
  return `${seed}_${key}`;
}

/** What the run reported, and its files. */
/** The convergence ladder's verdict on the run card: the level reached against the target, and the energy as mean +-
 *  std over the tail with its spread (the run's energy uncertainty). */
function ScfLadderLine({ rec }: { rec: ScfLadder }) {
  const lv = (x: number | null | undefined) => (x == null ? "?" : x.toExponential(2));   // 3 digits: 1.04e-6 is not 1e-6
  const why = rec.stopped === "stall" ? "stalled" : "max_iterations reached";
  return (
    <Stack gap={0} data-testid="qe-scf-ladder">
      <Text size="xs" c="orange">SCF accepted at {lv(rec.accepted_Ry)} Ry (target {lv(rec.target_Ry)} Ry): {why} after {rec.iterations} iterations
        {rec.median_Ry != null ? `, median accuracy of the last ${rec.median_iterations ?? "?"} ${lv(rec.median_Ry)} Ry` : ""}</Text>
      {rec.mean_eV != null && <Text size="xs" data-testid="qe-scf-energy">Energy {rec.mean_eV.toFixed(6)} eV ± {rec.std_meV?.toFixed(3)} meV
        (mean ± std over {rec.tail_iterations} iterations) · spread {rec.spread_meV?.toFixed(3)} meV over the last {Math.min(20, rec.iterations)}</Text>}
    </Stack>
  );
}

export function QeSummaryCard({ summary, files, seed, figures, job, part, stopped, cache }: { summary: QeSummary; files: Record<string, string>; seed: string;
  figures?: string | null; job?: Job; part?: PhononPart; stopped?: string;
  /** SKFitter's read of the run (<seed>_dft_cache.npz), a file of the run too */
  cache?: string | null }) {
  const getZip = useMutation({ mutationFn: () => download(`/files/${files["qe_run.zip"]}/download`, `${seed}_qe_run.zip`),
    onError: (e) => notifyError(e) });
  if (!summary) return null;
  const ph = summary.phonons;
  const fd = ph?.method === "finite_displacement";
  let steps: Record<string, { seconds?: number; iterations?: number }> = { ...(summary.steps ?? {}) };
  if (fd && steps.supercells == null && ph?.seconds_per_supercell?.length) {   // runs before 22 Dec: from the phonons
    steps = { supercells: { seconds: ph.seconds_per_supercell.reduce((a, v) => a + (v ?? 0), 0) }, ...steps };
  }
  const labels: Record<string, string> = fd ? { ...STEP_LABELS, phonons: "ph.x at Γ (LO-TO term)" } : STEP_LABELS;
  const fmt = (s?: number) => (s == null ? "?" : s < 10 ? `${s.toFixed(1)} s` : s < 90 ? `${Math.round(s)} s` : `${(s / 60).toFixed(1)} min`);
  const stepList = Object.entries(steps).map(([k, v]) => `${labels[k] ?? k} ${fmt(v.seconds)}${k === "scf" && v.iterations ? ` (${v.iterations} iterations)` : ""}`);
  const other = summary.seconds != null ? summary.seconds - Object.values(steps).reduce((a, v) => a + (v.seconds ?? 0), 0) : 0;
  return (
    <Card withBorder p="sm" data-testid="qe-summary">
      <Stack gap={4}>
        <Text size="sm" fw={600}>Quantum ESPRESSO {summary.qe_version ?? ""}{summary.recipe ? ` · ${summary.recipe}` : ""}</Text>
        {summary.kpoints_path != null && <Text size="xs">{summary.kpoints_path} k-points × {summary.bands} bands · {summary.electrons} electrons
          {summary.spinorbit ? " · spin-orbit" : summary.lsda ? " · spin-polarised" : ""}</Text>}
        {summary.fermi_energy_eV != null && <Text size="xs">{summary.fermi_source ?? "Fermi energy"}: {summary.fermi_energy_eV.toFixed(4)} eV
          {summary.gap_eV ? ` · ${summary.gap_direct ? "direct " : summary.gap_direct === false ? "indirect " : ""}gap along the path ${summary.gap_eV.toFixed(4)} eV`
            : summary.gap_eV === 0 ? " · no gap along the path" : ""}</Text>}
        {summary.total_magnetization != null && <Text size="xs" data-testid="qe-magnetization">Magnetisation: {summary.total_magnetization.toFixed(2)} μB/cell
          {summary.absolute_magnetization != null ? ` (absolute ${summary.absolute_magnetization.toFixed(2)})` : ""}
          {summary.site_moments?.length ? ` · per site ${summary.site_moments.map((m) => m.toFixed(2)).join(", ")} (spheres)` : ""}</Text>}
        {summary.hubbard_moments?.atoms?.length ? <Text size="xs" data-testid="qe-hubbard-moments" title={summary.hubbard_moments.definition}>
          Moments on the Hubbard projectors ({summary.hubbard_moments.projector}): {summary.hubbard_moments.atoms
            .map((a) => `${a.label ?? `atom ${a.atom}`} ${a.moment.toFixed(2)}`).join(", ")} μB</Text> : null}
        {summary.hubbard_v ? <Text size="xs" data-testid="qe-hubbard-v">Inter-site V: {summary.hubbard_v.pairs} atom pairs written
          {summary.hubbard_v.mismatch?.length ? ", NOT the same as pw.x's table" : ", the same as pw.x's table"}</Text> : null}
        {part && <Text size="xs" c={part.final ? undefined : "violet"} data-testid="qe-phonon-part">Phonons: part {part.index} of
          {" "}{Array.isArray(part.parts) ? part.parts.length : part.parts} (q-points {part.start_q}-{part.last_q})
          {part.final ? " - the last one: the phonons below are the whole q-mesh's."
            : " - its dynamical matrices are kept; the next part is queued by itself (see the runs below)."}</Text>}
        {stopped && <Text size="xs" c="red" data-testid="qe-phonons-stopped">{stopped}</Text>}
        {summary.phonons && (part?.final ?? true) && summary.phonons.gamma_cm1?.length > 0 && <Text size="xs" data-testid="qe-phonons">
          Phonons: {fd ? `finite displacements · supercell ${ph?.supercell_atoms != null ? `${ph.supercell_atoms} atoms` : (ph?.supercell ?? []).map((r) => `[${r.join(" ")}]`).join(" ")}, ${ph?.displacements ?? "?"} displaced`
            : `${summary.phonons.q_irreducible} q-points`} · up to {summary.phonons.max_cm1?.toFixed(1)} cm⁻¹ · at Γ
          {" "}{summary.phonons.gamma_cm1.map((v) => v.toFixed(1)).join(", ")} cm⁻¹
          {summary.phonons.epsilon_inf != null ? ` · ε∞ ${summary.phonons.epsilon_inf.toFixed(3)}` : ""}
          {summary.phonons.imaginary ? ` · imaginary modes down to ${summary.phonons.imaginary.min_cm1.toFixed(1)} cm⁻¹` : ""}</Text>}
        {summary.scf_convergence && summary.scf_convergence.stopped !== "converged" && <ScfLadderLine rec={summary.scf_convergence} />}
        {summary.relax && <Text size="xs" data-testid="qe-relax">Relaxation: {summary.relax.bfgs_steps} steps
          {summary.relax.converged ? "" : " (not converged)"}, energy {summary.relax.energy_change_eV >= 0 ? "+" : ""}{summary.relax.energy_change_eV.toFixed(3)} eV,
          {" "}largest move {summary.relax.max_displacement_A.toFixed(3)} Å{summary.relax.displacements[0] ? ` (atom ${summary.relax.displacements[0].atom})` : ""}</Text>}
        <Text size="xs" c="dimmed" data-testid="qe-steps">{fmt(summary.seconds)} on {summary.nprocs} process{summary.nprocs > 1 ? "es" : ""}:
          {" "}{[...stepList, ...(other >= 0.5 ? [`start-up and reading the results ${fmt(other)}`] : [])].join(", ")}</Text>
        {summary.queue && <Text size="xs" c="dimmed" data-testid="qe-queue">Queue: {summary.queue.label}
          {summary.queue.chosen ? " (chosen)" : " (automatic)"}</Text>}
        {!summary.dos && (summary.pdos_files ?? 0) > 0 && <Text size="xs" c="dimmed">The zip's pdos/ files are projections along the
          k-path, not a density of states: switch "Density of states" on in the settings for one.</Text>}
        {(summary.warnings ?? []).map((w) => <Text key={w} size="xs" c="orange">{w}</Text>)}
        {(files["qe_run.zip"] || figures || job?.figures_possible) && <Group gap="xs">
          {files["qe_run.zip"] && <Button size="xs" variant="default" loading={getZip.isPending} onClick={() => getZip.mutate()}
            title="The run: inputs, outputs, recipe, provenance record">Download data (.zip)</Button>}
          <MakeFigures job={job} variant="default" />
          {figures && <Button size="xs" variant="default" title="One PNG (300 dpi) and one SVG per plot of this run"
            onClick={() => download(`/files/${figures}/download`, `${seed}_dft_figures.zip`).catch(notifyError)}>
            Download figures (.zip)</Button>}</Group>}
        {Object.keys(files).length > 0 && <Accordion variant="default" chevronPosition="left" data-testid="qe-run-files">
          <Accordion.Item value="files">
            <Accordion.Control><Text size="xs">Files of this run ({Object.keys(files).length + (cache ? 1 : 0)})</Text></Accordion.Control>
            <Accordion.Panel>
              <Stack gap={2}>
                {[...Object.entries(files).map(([k, id]) => [runFileName(k, seed), id] as const),
                  ...(cache ? [[`${seed}_dft_cache.npz`, cache] as const] : [])].map(([name, id]) => (
                  <Group key={id} gap="xs" justify="space-between">
                    <Text size="xs" ff="monospace">{name}</Text>
                    <Button size="compact-xs" variant="subtle" onClick={() => download(`/files/${id}/download`, name).catch(notifyError)}>
                      Download</Button>
                  </Group>
                ))}
                <Text size="xs" c="dimmed">The data zip (Download data) holds all the others.</Text>
              </Stack>
            </Accordion.Panel>
          </Accordion.Item>
        </Accordion>}
      </Stack>
    </Card>
  );
}
