// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's surface results (D-4): the planar-averaged electrostatic potential of a slab run with its vacuum
// levels, the Fermi level and the work function (both sides with a dipole correction); the surface energy of a clean
// slab against its oriented bulk reference; and the adsorption energy of a slab with adsorbates against the clean slab
// and the gas-phase references, with the change of the work function.
import { Alert, Badge, Group, List, Select, Stack, Table, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ErrorBox } from "../../components/Errors";
import { PALETTE, Plot } from "../../components/Plot";
import { adsorptionEnergy, qeWorkFunction, surfaceEnergy, surfaceSetup, type SurfaceSetup, type WorkFunction } from "../../lib/qe";

const GRID = "#e9e9e6";

function Warnings({ w }: { w: string[] }) {
  if (!w.length) return null;
  return <Alert color="orange" p="xs"><List size="xs">{w.map((x) => <List.Item key={x}>{x}</List.Item>)}</List></Alert>;
}

/** The planar average along the normal, the Fermi level and the vacuum levels (the plateaus where they were read). */
export function potentialFigure(w: WorkFunction) {
  const p = w.profile;
  const f = w.work_function;
  const data: any[] = [{ x: p.z_A, y: p.v_eV, type: "scatter", mode: "lines", name: "planar average", line: { color: PALETTE[0], width: 1.5 },
    hovertemplate: "z = %{x:.2f} Å<br>V = %{y:.3f} eV<extra></extra>" }];
  data.push({ x: [0, p.c_A], y: [f.fermi_eV, f.fermi_eV], type: "scatter", mode: "lines", name: "Fermi level",
    line: { color: "#222222", width: 1, dash: "dash" }, hoverinfo: "skip" });
  const sides = [["top", f.plateaus.top, PALETTE[1]], ["bottom", f.plateaus.bottom, PALETTE[2]]] as const;
  for (const [name, pl, color] of sides) {
    data.push({ x: [pl.from_A, pl.to_A], y: [pl.level_eV, pl.level_eV], type: "scatter", mode: "lines", name: `vacuum (${name})`,
      line: { color, width: 3 }, hovertemplate: `vacuum level ${pl.level_eV.toFixed(3)} eV<extra></extra>` });
  }
  const zs = w.slab_z.map((x) => x * p.c_A);
  const layout = {
    xaxis: { title: { text: "z along the normal (Å)" }, range: [0, p.c_A], gridcolor: GRID, zeroline: false },
    yaxis: { title: { text: "Potential (eV)" }, gridcolor: GRID },
    shapes: [{ type: "rect", xref: "x", yref: "paper", x0: zs[0], x1: zs[1], y0: 0, y1: 1, fillcolor: "rgba(120,120,120,0.08)", line: { width: 0 } }],
    legend: { orientation: "h", x: 1, xanchor: "right", y: 1.12 }, margin: { l: 60, r: 20, t: 40, b: 50 },
  };
  return { data, layout };
}

export function WorkFunctionView({ jobId }: { jobId: string }) {
  const q = useQuery({ queryKey: ["qe-work-function", jobId], queryFn: () => qeWorkFunction(jobId), retry: false });
  const w = q.data;
  const fig = useMemo(() => (w ? potentialFigure(w) : null), [w]);
  const f = w?.work_function;
  return (
    <Stack gap="xs" data-testid="work-function">
      <ErrorBox error={q.error} />
      {w && f && <>
        <Group gap={6}>
          <Text size="sm" fw={600}>Work function</Text>
          {f.dipole_correction ? <>
            <Badge variant="light" color="teal">top face {f.work_function_top_eV.toFixed(3)} eV</Badge>
            <Badge variant="light" color="gray">bottom face {f.work_function_bottom_eV.toFixed(3)} eV</Badge>
          </> : <Badge variant="light" color="teal">{f.work_function_eV.toFixed(3)} eV</Badge>}
          {w.surface?.adsorbate_label && <Badge variant="light" color="cyan">{w.surface.adsorbate_label}</Badge>}
        </Group>
        <Warnings w={f.warnings} />
        {fig && <Plot data={fig.data} layout={fig.layout} height={380} />}
        <Text size="xs" c="dimmed">The bare plus Hartree potential (pp.x) averaged over each plane parallel to the surface; the work function is
          the vacuum level minus the Fermi energy ({f.fermi_eV.toFixed(3)} eV).{f.dipole_correction
            ? ` With the dipole correction each side has its own vacuum level (a step of ${f.step_eV.toFixed(3)} eV): the top face is the relaxed one, or the one with the adsorbates.`
            : " Both faces alike: one vacuum level."} Semi-local functionals usually give work functions within a few tenths of an eV of experiment.</Text>
      </>}
    </Stack>
  );
}

export function SurfaceEnergyView({ jobId }: { jobId: string }) {
  const setup = useQuery({ queryKey: ["qe-surface-setup", jobId], queryFn: () => surfaceSetup(jobId), retry: false });
  const s = setup.data;
  const [bulk, setBulk] = useState<string | null>(null);
  const chosen = bulk ?? s?.bulk[0]?.job_id ?? null;
  const q = useQuery({ queryKey: ["qe-surface-energy", jobId, chosen], queryFn: () => surfaceEnergy(jobId, chosen),
    enabled: !!chosen, retry: false });
  const r = q.data;
  return (
    <Stack gap="xs" data-testid="surface-energy">
      <ErrorBox error={setup.error} />
      {s && <>
        {s.bulk.length === 0 && <Alert color="orange" p="xs">No oriented bulk reference of this slab in the project: make it in the
          Surfaces tab (from the slab's recipe) and run it.</Alert>}
        {s.bulk.length > 0 && <Select size="xs" w={320} label="Oriented bulk reference" value={chosen} allowDeselect={false}
          data={s.bulk.map((b) => ({ value: b.job_id, label: b.name ?? b.job_id }))} onChange={setBulk} />}
      </>}
      <ErrorBox error={q.error} />
      {r && <>
        <Group gap={6}>
          <Text size="sm" fw={600}>Surface energy</Text>
          <Badge variant="light" color="teal">{r.relaxed_J_m2.toFixed(3)} J/m² ({r.faces})</Badge>
          <Badge variant="light" color="gray">unrelaxed {r.unrelaxed_J_m2.toFixed(3)} J/m²</Badge>
        </Group>
        <Warnings w={r.warnings} />
        <Table fz="xs" verticalSpacing={2} data-testid="surface-energy-table">
          <Table.Tbody>
            <Table.Tr><Table.Td>γ unrelaxed</Table.Td><Table.Td>{r.unrelaxed_eV_A2.toFixed(5)} eV/Å² = {r.unrelaxed_J_m2.toFixed(3)} J/m²</Table.Td></Table.Tr>
            <Table.Tr><Table.Td>γ relaxed ({r.faces})</Table.Td><Table.Td>{r.relaxed_eV_A2.toFixed(5)} eV/Å² = {r.relaxed_J_m2.toFixed(3)} J/m²</Table.Td></Table.Tr>
            <Table.Tr><Table.Td>Relaxation energy</Table.Td><Table.Td>{r.relaxation_eV.toFixed(4)} eV</Table.Td></Table.Tr>
            <Table.Tr><Table.Td>Bulk cells in the slab</Table.Td><Table.Td>{r.bulk_units}</Table.Td></Table.Tr>
            <Table.Tr><Table.Td>Surface area</Table.Td><Table.Td>{r.area_A2.toFixed(3)} Å²</Table.Td></Table.Tr>
          </Table.Tbody>
        </Table>
        <Text size="xs" c="dimmed">γ = (E_slab − n E_bulk) / 2A with the slab's two faces; with the bottom layers held fixed only the top face
          relaxes, so its relaxed γ is γ_unrelaxed + ΔE_relax / A. Experimental surface energies (from the surface tension of the liquid metal,
          averaged over faces) are usually 10-30 % above PBE's.</Text>
      </>}
    </Stack>
  );
}

/** The default references: the newest molecule run of each species, else its element reference. */
export function defaultRefs(s: SurfaceSetup): Record<string, string> {
  const out: Record<string, string> = {};
  for (const sp of s.needed) {
    const m = s.molecules[sp]?.[0] ?? s.elements[sp]?.[0];
    if (m) out[sp] = m.job_id;
  }
  return out;
}

export function AdsorptionView({ jobId }: { jobId: string }) {
  const setup = useQuery({ queryKey: ["qe-surface-setup", jobId], queryFn: () => surfaceSetup(jobId), retry: false });
  const s = setup.data;
  return (
    <Stack gap="xs" data-testid="adsorption">
      <ErrorBox error={setup.error} />
      {s && <AdsorptionForm s={s} jobId={jobId} key={jobId} />}
    </Stack>
  );
}

function AdsorptionForm({ s, jobId }: { s: SurfaceSetup; jobId: string }) {
  const [clean, setClean] = useState<string | null>(s.clean.find((c) => c.reference)?.job_id ?? s.clean[0]?.job_id ?? null);
  const [refs, setRefs] = useState<Record<string, string>>(() => defaultRefs(s));
  const ready = !!clean && s.needed.every((sp) => refs[sp]);
  const q = useQuery({ queryKey: ["qe-adsorption", jobId, clean, JSON.stringify(refs)], queryFn: () => adsorptionEnergy(jobId, clean, refs),
    enabled: ready, retry: false });
  const r = q.data;
  return (
    <>
      <Group gap="xs" align="flex-end">
        <Select size="xs" w={300} label="Clean slab" value={clean} onChange={setClean} allowDeselect={false}
          placeholder="none in the project" data={s.clean.map((c) => ({ value: c.job_id, label: `${c.name ?? c.job_id}${c.reference ? " (reference)" : ""}` }))} />
        {s.needed.map((sp) => (
          <Select key={sp} size="xs" w={220} label={`${sp} reference`} value={refs[sp] ?? null} clearable
            placeholder={(s.molecules[sp] ?? s.elements[sp] ?? []).length ? "choose" : "none in the project"}
            data={[...(s.molecules[sp] ?? []), ...(s.elements[sp] ?? [])].map((x) => ({ value: x.job_id, label: x.name ?? x.job_id }))}
            onChange={(v) => setRefs((m) => { const n = { ...m }; if (v) n[sp] = v; else delete n[sp]; return n; })} />
        ))}
      </Group>
      {!ready && <Text size="xs" c="dimmed">Make and run the clean slab and the gas references in the Surfaces tab (from this run's recipe).</Text>}
      <ErrorBox error={q.error} />
      {r && <>
        <Group gap={6}>
          <Text size="sm" fw={600}>Adsorption energy</Text>
          <Badge variant="light" color="teal">{r.adsorption_eV.toFixed(3)} eV per {r.label}</Badge>
          <Badge variant="light" color="gray">{r.coverage_ML} ML</Badge>
          {r.work_function_change_eV != null && <Badge variant="light" color="grape">Δφ {r.work_function_change_eV >= 0 ? "+" : ""}{r.work_function_change_eV.toFixed(3)} eV</Badge>}
        </Group>
        <Warnings w={r.warnings} />
        <Text size="xs">E_ads = [E(slab + adsorbates) − E(clean slab) − Σ E(reference)] / {r.adsorbates}; references:
          {" "}{r.reference_runs.map((x) => `${x.species} ${x.energy_eV.toFixed(3)} eV (${x.name})`).join("; ")}. Negative: bound.</Text>
        <Text size="xs" c="dimmed">An element's reference is its standard state per atom (½ O₂ for O, whose binding PBE overestimates); compare
          adsorption sites with the same references. PBE is known to put CO on Pt(111) in the hollow, where experiment finds it on top.</Text>
      </>}
    </>
  );
}
