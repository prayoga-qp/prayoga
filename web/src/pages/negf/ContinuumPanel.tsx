// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Model step, "Continuum wire" tab (phase SC3): a k·p band edge - E0, masses, k-linear spin-orbit term, g-tensor -
// on a grid for a wire along z with a circular or rectangular cross-section: real wire sizes (60 nm) in every NEGF
// and superconducting calculation. The parameters can be fitted to a band edge of another model of the project (an SK
// fit or a Wannier model, e.g. Te at H).
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Button, Card, Checkbox, Group, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useMutation } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { notifyError } from "../../components/Errors";
import { post, type Job, type ProjectDetail } from "../../lib/api";
import { circleSubband, continuumParams, continuumPreset, continuumProblems, crossSectionPoints, defaultContinuum, fromFit, K_POINTS,
  type ContinuumForm, type SocKind } from "../../lib/continuum";
import { useLiveJob } from "../../lib/hooks";
import type { NegfMemory } from "../../lib/negf";

function N({ label, value, onChange, unit, step, min }: { label: string; value: number; onChange: (v: number) => void; unit?: string; step?: number; min?: number }) {
  return <NumberField size="xs" label={label} value={value} step={step} min={min} decimalScale={6}
    rightSection={unit ? <Text size="xs" c="dimmed">{unit}</Text> : undefined} rightSectionWidth={unit ? 50 : undefined}
    onChange={(v) => onChange(typeof v === "number" ? v : Number(v) || 0)} />;
}

function FitCard({ project, onFit }: { project: ProjectDetail; onFit: (p: Record<string, any>) => void }) {
  const models = useMemo(() => (project.files ?? []).filter((f) => /_model\.json(\.gz)?$/.test(f.name) && f.status === "ready"), [project.files]);
  const [file, setFile] = useState<string | null>(null);
  const [kp, setKp] = useState("H");
  const [k, setK] = useState<number[]>(K_POINTS[1].k);
  const [band, setBand] = useState("vbm");
  const [nv, setNv] = useState(0);                                   // number of valence bands (0: from E_F or the scissor)
  const [jobId, setJobId] = useState<string | undefined>();
  const { job } = useLiveJob(jobId);
  useEffect(() => { if (job?.status === "succeeded" && job.result?.params) onFit(job.result.params); }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const run = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: "negf.continuum_fit", project_id: project.id, params: { model_file: file, k0_frac: k, band, ...(nv > 0 && band !== "auto" ? { n_valence: nv } : {}) } }),
    onSuccess: (j) => setJobId(j.id),
    onError: (e) => notifyError(e),
  });
  return (
    <Card withBorder p="xs" data-testid="continuum-fit">
      <Text size="sm" fw={600} mb={4}>Fit to a band edge of a model</Text>
      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing={6}>
        <Select size="xs" label="Model file of this project" placeholder={models.length ? "choose" : "none yet"} data={models.map((f) => ({ value: f.id, label: f.name }))}
          value={file} onChange={setFile} searchable />
        <Select size="xs" label="k-point" allowDeselect={false} value={kp}
          data={[...K_POINTS.map((p) => ({ value: p.value, label: p.label })), { value: "custom", label: "other (fractional)" }]}
          onChange={(v) => { setKp(v ?? "G"); const p = K_POINTS.find((x) => x.value === v); if (p) setK(p.k); }} />
        <Select size="xs" label="Band edge" allowDeselect={false} value={band} onChange={(v) => setBand(v ?? "auto")}
          data={[{ value: "vbm", label: "valence (top pair; after a scissor: its valence bands)" }, { value: "cbm", label: "conduction (lowest above E_F)" },
            { value: "auto", label: "nearest E_F" }]} />
      </SimpleGrid>
      {band !== "auto" && <Group grow gap={4} mt={4}><N label="valence bands (0: those below E_F, or the scissor's)" min={0} step={1} value={nv}
        onChange={(v) => setNv(Math.max(0, Math.round(v)))} /><div /></Group>}
      {kp === "custom" && <Group grow gap={4} mt={4}>{[0, 1, 2].map((i) => <N key={i} label={`k${i + 1}`} step={0.05} value={k[i]}
        onChange={(v) => setK(k.map((x, j) => (j === i ? v : x)))} />)}</Group>}
      <Group mt={6} gap="xs">
        <Button title={runNote ?? undefined} size="xs" variant="light" disabled={!!runNote || !file} loading={run.isPending || job?.status === "running" || job?.status === "queued"}
          onClick={() => run.mutate()}>Fit</Button>
        {job?.status === "failed" && <Text size="xs" c="red">{job.error}</Text>}
        {job?.status === "succeeded" && <Text size="xs" c="teal">Fitted: {job.result?.params?.band}, E0 = {job.result?.params?.E0_meV} meV,
          masses {job.result?.params?.masses?.map((m: number) => m.toFixed(3)).join(", ")} mₑ{job.result?.params?.splitting_meV > 0 &&
          `, pair split by 2Δ = ${(2 * job.result?.params?.splitting_meV).toFixed(1)} meV, β_zz = ${job.result?.params?.soc_meV_nm?.[2]?.[2]} meV nm (two valleys)`} (largest
          residual {job.result?.params?.fit?.max_residual_meV} meV).</Text>}
      </Group>
      <Text size="xs" c="dimmed" mt={4}>Masses from the curvature of the edge's pair along x, y, z (its average); a k-linear term from its splitting (its
        orientation is not determined: a radial texture is assumed - check it against the model's spin texture). A pair already split at the
        k-point (Te's H4 / H5 at H) gives Δ and β_zz from the curvature of the splitting, in two valleys (H and H'). The model's axes are the lab
        axes: the wire is along z (the c axis of Te). E0 relative to E_F. A DFT semimetal (PBE Te) has bands on both sides of E_F near the
        edge: give the number of valence bands (Band edges reports it) and fit the model as built - a scissor moves only the conduction
        bands, so the valence pair is the same.</Text>
    </Card>
  );
}

export function ContinuumPanel({ project, mem, remember, update, started }: {
  project: ProjectDetail; mem: NegfMemory; remember: (m: Partial<NegfMemory>) => void; update?: (m: Partial<NegfMemory>) => void;
  started: (j: Job, source: NegfMemory["source"]) => void;
}) {
  const f = mem.continuum ?? defaultContinuum();
  const set = (next: Partial<ContinuumForm>) => (update ?? remember)({ continuum: { ...f, ...next } });
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const build = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: "negf.model", project_id: project.id, params: { continuum: continuumParams(f) } }),
    onSuccess: (j) => { remember({ continuum: f }); started(j, { kind: "continuum", name: f.seed.trim() || "continuum" }); },
    onError: (e) => notifyError(e),
  });
  const problems = continuumProblems(f);
  const n = crossSectionPoints(f);
  return (
    <Stack gap="sm" data-testid="continuum-panel">
      <Text size="sm" c="dimmed">A band edge as a continuum (k·p) model on a grid: a wire along z with a hard-wall cross-section. Every
        calculation - transmission, the superconducting contacts, Andreev levels, Coulomb diamonds - runs on it as on an atomistic model,
        at real sizes (60 nm wires: a few hundred grid points per slice).</Text>
      <Group gap="xs">
        <Text size="sm" fw={600}>Presets:</Text>
        <Button size="compact-xs" variant="light" onClick={() => update ? update({ continuum: continuumPreset("insb", f) }) : remember({ continuum: continuumPreset("insb", f) })}>InSb-like electron wire</Button>
        <Button size="compact-xs" variant="light" onClick={() => update ? update({ continuum: continuumPreset("te", f) }) : remember({ continuum: continuumPreset("te", f) })}>Te hole wire (start; fit it)</Button>
      </Group>
      <FitCard project={project} onFit={(p) => (update ?? remember)({ continuum: fromFit(f, p) })} />
      <Card withBorder p="xs">
        <Text size="sm" fw={600} mb={4}>Band</Text>
        <SimpleGrid cols={{ base: 2, sm: 5 }} spacing={6}>
          <Select size="xs" label="Band" allowDeselect={false} value={f.band} onChange={(v) => set({ band: (v ?? "conduction") as ContinuumForm["band"] })}
            data={[{ value: "conduction", label: "conduction (electrons)" }, { value: "valence", label: "valence (holes)" }]} />
          <N label="Edge E0" unit="meV" step={1} value={f.E0_meV} onChange={(E0_meV) => set({ E0_meV })} />
          {[0, 1, 2].map((i) => <N key={i} label={`m${"xyz"[i]}`} unit="mₑ" min={0.001} step={0.005} value={f.masses[i]}
            onChange={(v) => set({ masses: f.masses.map((x, j) => (j === i ? v : x)) })} />)}
        </SimpleGrid>
        <SimpleGrid cols={{ base: 2, sm: 4 }} spacing={6} mt={6}>
          <Select size="xs" label="Spin–orbit (k-linear)" allowDeselect={false} value={f.soc_kind} onChange={(v) => set({ soc_kind: (v ?? "none") as SocKind })}
            data={[{ value: "none", label: "none" }, { value: "rashba", label: "Rashba α (k_z σ across)" }, { value: "radial", label: "radial β (k·σ, Te)" },
              { value: "dresselhaus", label: "Dresselhaus" }, { value: "custom", label: "a 3×3 tensor" }]} />
          {f.soc_kind !== "none" && f.soc_kind !== "custom" && <N label="strength" unit="meV nm" step={1} value={f.soc_strength} onChange={(soc_strength) => set({ soc_strength })} />}
          {f.soc_kind === "rashba" && <Select size="xs" label="spin–orbit field along" allowDeselect={false} value={f.soc_axis}
            onChange={(v) => set({ soc_axis: (v ?? "x") as "x" | "y" })} data={[{ value: "x", label: "x" }, { value: "y", label: "y" }]} />}
          <N label="pair splitting Δ (2Δ at k0)" unit="meV" min={0} step={1} value={f.splitting_meV ?? 0}
            onChange={(splitting_meV) => set({ splitting_meV, valleys: splitting_meV > 0 ? 2 : f.valleys ?? 1 })} />
          <Checkbox size="xs" mt={22} label="two valleys (k0 and its time-reversal partner, H and H')" checked={(f.valleys ?? 1) === 2 || (f.splitting_meV ?? 0) > 0}
            disabled={(f.splitting_meV ?? 0) > 0} onChange={(e) => set({ valleys: e.currentTarget.checked ? 2 : 1 })} />
          {[0, 1, 2].map((i) => <N key={i} label={`g${"xyz"[i]}${"xyz"[i]} (kept)`} step={0.5} value={f.g_diag[i]}
            onChange={(v) => set({ g_diag: f.g_diag.map((x, j) => (j === i ? v : x)) })} />)}
        </SimpleGrid>
        {f.soc_kind === "custom" && (
          <SimpleGrid cols={3} spacing={4} mt={6}>
            {[0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => <N key={`${r}${c}`} label={`β k${"xyz"[r]} σ${"xyz"[c]}`} unit="meV nm" value={f.soc_custom[r][c]}
              onChange={(v) => set({ soc_custom: f.soc_custom.map((row, i) => row.map((x, j) => (i === r && j === c ? v : x))) })} />))}
          </SimpleGrid>
        )}
        <Text size="xs" c="dimmed" mt={4}>H = E0 ± Σ ħ²k²/2mᵢ + Σ βᵢⱼ kᵢ σⱼ + Δ σ_x. With two valleys σ is a pseudospin and each grid point holds the
          valley and its time-reversal partner (the superconducting pairing pairs them); the g-tensor then acts on the valley index - g_zz splits H
          from H'. The g-tensor is kept with the model for reference; the superconducting calculations take the one entered in Contacts &amp; fields.</Text>
      </Card>
      <Card withBorder p="xs">
        <Text size="sm" fw={600} mb={4}>Wire and grid</Text>
        <SimpleGrid cols={{ base: 2, sm: 4 }} spacing={6}>
          <SegmentedControl size="xs" value={f.cross_section} onChange={(v) => set({ cross_section: v as ContinuumForm["cross_section"] })}
            data={[{ value: "circle", label: "circle" }, { value: "rectangle", label: "rectangle" }]} />
          {f.cross_section === "circle"
            ? <N label="diameter" unit="nm" min={1} value={f.diameter_nm} onChange={(diameter_nm) => set({ diameter_nm })} />
            : <Group grow gap={4}>{[0, 1].map((i) => <N key={i} label={`W${"xy"[i]}`} unit="nm" value={f.width_nm[i]}
              onChange={(v) => set({ width_nm: f.width_nm.map((x, j) => (j === i ? v : x)) })} />)}</Group>}
          <N label="grid spacing a" unit="nm" min={0.1} step={0.5} value={f.grid_nm} onChange={(grid_nm) => set({ grid_nm })} />
          <TextInput size="xs" label="Model name" value={f.seed} onChange={(e) => set({ seed: e.currentTarget.value })} />
        </SimpleGrid>
        <Text size="xs" c="dimmed" mt={4}>{n} grid points per slice (×2 spins{(f.valleys ?? 1) === 2 || (f.splitting_meV ?? 0) > 0 ? ", ×2 valleys" : ""}; ×2 again for electrons and holes), slices of {f.grid_nm} nm along the wire:
          a 1 µm wire is {Math.round(1000 / Math.max(f.grid_nm, 0.1))} slices. {f.cross_section === "circle" && f.diameter_nm > 0 &&
          `Lowest subband ≈ ${circleSubband(f).toPrecision(3)} meV above the edge (continuum limit) - the grid should resolve it: a ≪ diameter.`}</Text>
      </Card>
      {problems.length > 0 && <Alert color="gray" p="xs"><Text size="xs">{problems.join(" ")}</Text></Alert>}
      <Group><Button title={runNote ?? undefined} onClick={() => build.mutate()} loading={build.isPending} disabled={!!runNote || problems.length > 0}>Build the continuum model</Button></Group>
    </Stack>
  );
}
