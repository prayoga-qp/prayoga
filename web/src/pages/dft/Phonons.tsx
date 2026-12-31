// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Phonons by DFPT (P3) and by finite displacements (P4, claude/dft-phonons-plan.md): the Phonons tab of the DFT form -
// the recipe's `phonons` block (DFPT: q-mesh or spacing, tr2_ph, the acoustic sum rule, epsilon_inf / Born charges,
// alpha_mix; finite displacements: the supercell, the displacement, the LO-TO term; both: the DOS), with what the
// server's Check says about it (q-points or supercells, the time, the memory, the parts) - and the Phonons result
// view: the dispersion and the DOS (cm-1 / THz / meV), the frequencies at Gamma (with the acoustic sum rule; ph.x's
// own beside them), epsilon_inf and the Born charges.
import { Alert, Badge, Checkbox, Group, Select, SimpleGrid, Stack, Switch, Table, Text, Tooltip } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { NumberField } from "../../components/NumberField";
import { ErrorBox } from "../../components/Errors";
import { Plot } from "../../components/Plot";
import { WrapChoice } from "../../components/WrapChoice";
import { fmtPhononPlan, fromCm1, getIn, PHONON_UNITS, qePhonons, withPhononMethod, withPhonons, type PhononPlan,
  type PhononUnit, type QeIssue, type QePhonons, type Recipe } from "../../lib/qe";

const GRID = "#e9e9e6";
const ASR = [{ value: "crystal", label: "crystal (default)" }, { value: "simple", label: "simple" }, { value: "one-dim", label: "one-dim" },
  { value: "zero-dim", label: "zero-dim" }, { value: "no", label: "no" }];
const DIELECTRIC = [{ value: "auto", label: "auto (insulators: fixed occupations)" }, { value: "true", label: "on" }, { value: "false", label: "off" }];
const METHODS = [{ value: "dfpt", label: "DFPT (ph.x)" }, { value: "finite_displacement", label: "Finite displacements (phonopy)" }];
const NAC = [{ value: "auto", label: "auto (insulators: ph.x at Γ)" }, { value: "off", label: "off" }];

const num = (v: unknown): number | undefined => (typeof v === "number" ? v : undefined);

/** The Phonons tab: the block, and the server's view of it (its plan, and its errors / warnings about phonons). */
export function PhononsPanel({ recipe, onChange, plan, issues }: {
  recipe: Recipe; onChange: (r: Recipe) => void; plan?: PhononPlan | null; issues?: QeIssue[];
}) {
  const ph = (recipe.phonons && typeof recipe.phonons === "object" ? recipe.phonons : null) as Record<string, unknown> | null;
  const on = recipe.phonons != null && recipe.phonons !== false;
  const set = (patch: Record<string, unknown>) => onChange(withPhonons(recipe, true, patch));
  const qmesh = Array.isArray(ph?.qmesh) ? (ph!.qmesh as number[]) : null;
  // the DOS is on unless dos: false (the server's default: a mesh of 20 per periodic axis, 1 cm-1 bins)
  const dosOn = ph?.dos !== false;
  const dos = (ph?.dos && typeof ph.dos === "object" ? ph.dos : {}) as { mesh?: number[]; deltaE?: number };
  const mine = (issues ?? []).filter((i) => i.where.startsWith("phonons") || i.code.startsWith("phonons") || i.code === "limit.phonons");
  const convThr = num(getIn(recipe, ["electrons", "conv_thr"]));
  const fd = ph?.method === "finite_displacement";
  return (
    <Stack gap="sm" data-testid="phonons-tab">
      <Switch size="sm" label="Phonons (after the SCF: DFPT with ph.x, or finite displacements with phonopy)" checked={on}
        data-testid="phonons-switch"
        onChange={(e) => onChange(withPhonons(recipe, e.currentTarget.checked))} />
      {!on && <Text size="xs" c="dimmed">Phonon frequencies along the band path (and a phonon DOS), the frequencies at Γ, and for
        insulators ε∞ and the Born effective charges, by density-functional perturbation theory (Quantum ESPRESSO's ph.x) or by
        finite displacements in a supercell (phonopy; also for what ph.x cannot do: U+V, hybrids, meta-GGA, non-collinear PAW).
        Relax the structure first with the Relaxation tab's Phonon-grade preset (forces 1e-5 Ry/bohr, conv_thr 1e-12 Ry).</Text>}
      {on && <>
        {mine.filter((i) => i.level === "error").map((i) => <Alert key={i.code + i.message} color="red" p="xs">{i.message}</Alert>)}
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
          <Select size="xs" label="Method" value={fd ? "finite_displacement" : "dfpt"} allowDeselect={false} data-testid="phonons-method"
            data={METHODS} onChange={(v) => v && onChange(withPhononMethod(recipe, v as "dfpt" | "finite_displacement"))} />
          {!fd && <Checkbox size="xs" mt={22} label="q-mesh from the spacing" checked={!qmesh} data-testid="phonons-qmesh-auto"
            onChange={(e) => set(e.currentTarget.checked ? { qmesh: undefined } : { qmesh: [4, 4, 4], qspacing: undefined })} />}
        </SimpleGrid>
        {fd && <FdFields ph={ph ?? {}} set={set} />}
        {fd ? null : qmesh ? (
          <SimpleGrid cols={3} spacing="xs">
            {[0, 1, 2].map((i) => (
              <NumberField key={i} size="xs" label={`q${i + 1}`} value={qmesh[i]} min={1} max={32} integer data-testid={`phonons-q${i + 1}`}
                onChange={(v) => typeof v === "number" && set({ qmesh: qmesh.map((x, j) => (j === i ? v : x)) })} />
            ))}
          </SimpleGrid>
        ) : (
          <NumberField size="xs" w={200} label="q-spacing (1/Å, with 2π)" positive data-testid="phonons-qspacing"
            placeholder="0.5 (default)" value={num(ph?.qspacing) ?? ""} min={0.05} max={5}
            onChange={(v) => set({ qspacing: v === "" ? undefined : v })} />
        )}
        {!fd && <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="xs">
          <NumberField size="xs" label="tr2_ph" positive placeholder="1e-14 (default)" value={num(ph?.tr2_ph) ?? ""} max={1e-8}
            description="1e-16 for polar crystals and soft modes" data-testid="phonons-tr2"
            onChange={(v) => set({ tr2_ph: v === "" ? undefined : v })} />
          <Select size="xs" label="Acoustic sum rule" data={ASR} value={String(ph?.asr ?? "crystal")} allowDeselect={false}
            onChange={(v) => v && set({ asr: v === "crystal" ? undefined : v })} data-testid="phonons-asr" />
          <Select size="xs" label="ε∞ and Born charges" data={DIELECTRIC} allowDeselect={false} data-testid="phonons-dielectric"
            value={ph?.dielectric === true ? "true" : ph?.dielectric === false ? "false" : "auto"}
            onChange={(v) => v && set({ dielectric: v === "auto" ? undefined : v === "true" })} />
        </SimpleGrid>}
        <Group gap="xs" align="flex-end">
          <Checkbox size="xs" label={`Phonon density of states (${fd ? "phonopy" : "matdyn.x"} on a q-mesh)`} checked={dosOn}
            data-testid="phonons-dos"
            onChange={(e) => set({ dos: e.currentTarget.checked ? undefined : false })} />
          {dosOn && [0, 1, 2].map((i) => (
            <NumberField key={i} size="xs" w={70} label={`m${i + 1}`} integer min={1} max={200} placeholder="auto"
              value={dos.mesh?.[i] ?? ""} data-testid={`phonons-dos-m${i + 1}`}
              onChange={(v) => set({ dos: v === "" ? { ...dos, mesh: undefined }
                : { ...dos, mesh: [0, 1, 2].map((j) => (j === i ? v : dos.mesh?.[j] ?? 20)) } })} />
          ))}
          {dosOn && <NumberField size="xs" w={110} label="bin (cm⁻¹)" positive placeholder="1" value={dos.deltaE ?? ""}
            onChange={(v) => set({ dos: { ...dos, deltaE: v === "" ? undefined : v } })} />}
          {!fd && <NumberField size="xs" w={140} label="alpha_mix (expert)" positive placeholder="ph.x's" value={num(ph?.alpha_mix) ?? ""}
            max={1} onChange={(v) => set({ alpha_mix: v === "" ? undefined : v })} />}
        </Group>
        <Text size="xs" c="dimmed">The dispersion follows the recipe's band path (Band path tab); a path of its own: phonons.path in the
          YAML. {convThr != null && convThr > 1e-12 ? `The SCF's conv_thr is ${convThr}: phonons want 1e-12 Ry or tighter (Relaxation tab, Phonon-grade).` : ""}</Text>
        {plan && <Alert color={plan.parts ? "blue" : "red"} p="xs" data-testid="phonons-plan">
          <Text size="xs">{fmtPhononPlan(plan)} on {plan.nprocs} process{plan.nprocs === 1 ? "" : "es"}
            {plan.lane ? ` (${plan.lane}${plan.parts && plan.parts.length > 1 ? ", every part" : ""})` : ""} (rough).</Text>
          {plan.method !== "finite_displacement" && plan.parts && plan.parts.length > 1 && <Text size="xs">Too long for one job:
            {" "}{plan.parts.length} jobs one after another (q-points{" "}
            {plan.parts.map(([a, b]) => (a === b ? `${a}` : `${a}-${b}`)).join(", ")}), each with its own SCF; the last adds q2r.x, matdyn.x
            and the bands. Each counts in your Quantum ESPRESSO hours.</Text>}
          {plan.method === "finite_displacement" && plan.parts && plan.parts.length > 1 && <Text size="xs" data-testid="phonons-fd-parts">
            Too long for one job: {plan.parts.length} jobs one after another ({plan.parts.map(([a, b]) => fdSpan(a, b, plan.items ?? 0)).join("; ")}).
            Each counts in your Quantum ESPRESSO hours.</Text>}
          {plan.method === "finite_displacement" && plan.nac && <Text size="xs">LO-TO term: {plan.nac.reason}.</Text>}
          {plan.method === "finite_displacement" && plan.smaller && <Text size="xs" c="dimmed" data-testid="phonons-fd-smaller">
            A smaller supercell, {plan.smaller.description} ({plan.smaller.atoms} atoms
            {plan.smaller.memory_mb != null ? `, about ${(plan.smaller.memory_mb / 1024).toFixed(1)} GB` : ""}), would interpolate
            {" "}{plan.smaller.interpolated.join(", ") || "no labelled point"}: set it as the supercell to use it.</Text>}
        </Alert>}
      </>}
    </Stack>
  );
}

/** "supercells 1-3", "supercell 4 and the cell", "the cell" (item n of n + 1 items is the cell's own run). */
export function fdSpan(a: number, b: number, items: number): string {
  const lastSc = Math.min(b, items - 1);
  const sc = a < lastSc ? `supercells ${a}-${lastSc}` : a <= items - 1 ? `supercell ${a}` : "";
  return [sc, b === items ? "the cell" : ""].filter(Boolean).join(" and ");
}

/** The finite-displacement fields: the supercell (from supercell_min_length, n1 x n2 x n3, or a matrix from the
 * YAML), the displacement, the LO-TO term. */
function FdFields({ ph, set }: { ph: Record<string, unknown>; set: (p: Record<string, unknown>) => void }) {
  const sc = ph.supercell;
  const diag = Array.isArray(sc) && sc.length === 3 && sc.every((x) => typeof x === "number") ? (sc as number[]) : null;
  const matrix = Array.isArray(sc) && !diag ? (sc as number[][]) : null;
  const mode = diag ? "diag" : matrix ? "matrix" : "auto";
  const nac = ph.nac;
  return (
    <Stack gap="xs" data-testid="phonons-fd">
      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="xs">
        <Select size="xs" label="Supercell" allowDeselect={false} value={mode} data-testid="phonons-fd-supercell"
          data={[{ value: "auto", label: "auto (distance to the images)" }, { value: "diag", label: "n1 × n2 × n3 of the cell" },
            ...(matrix ? [{ value: "matrix", label: "a matrix (YAML)" }] : [])]}
          onChange={(v) => v && set(v === "auto" ? { supercell: undefined } : v === "diag" ? { supercell: [2, 2, 2], supercell_min_length: undefined } : {})} />
        <NumberField size="xs" label="displacement (Å)" positive placeholder="0.01 (default)" value={num(ph.displacement) ?? ""}
          min={0.002} max={0.05} data-testid="phonons-fd-displacement" onChange={(v) => set({ displacement: v === "" ? undefined : v })} />
        <Select size="xs" label="LO-TO term (ε∞, Born charges)" allowDeselect={false} data-testid="phonons-fd-nac"
          data={typeof nac === "object" && nac ? [...NAC, { value: "given", label: "given (YAML)" }] : NAC}
          value={typeof nac === "object" && nac ? "given" : nac === "off" || nac === false ? "off" : "auto"}
          onChange={(v) => v && v !== "given" && set({ nac: v === "auto" ? undefined : "off" })} />
      </SimpleGrid>
      {mode === "auto" && <NumberField size="xs" w={260} label="atoms at least this far from their images (Å)" positive
        placeholder="10 (default)" value={num(ph.supercell_min_length) ?? ""} min={3} max={40} data-testid="phonons-fd-minlength"
        onChange={(v) => set({ supercell_min_length: v === "" ? undefined : v })} />}
      {mode === "diag" && <SimpleGrid cols={3} spacing="xs">
        {[0, 1, 2].map((i) => (
          <NumberField key={i} size="xs" label={`n${i + 1}`} value={diag![i]} min={1} max={20} integer data-testid={`phonons-fd-n${i + 1}`}
            onChange={(v) => typeof v === "number" && set({ supercell: diag!.map((x, j) => (j === i ? v : x)) })} />
        ))}
      </SimpleGrid>}
      {mode === "matrix" && <Text size="xs" data-testid="phonons-fd-matrix">The supercell matrix from the YAML: [{matrix!.map((r) => `[${r.join(", ")}]`).join(", ")}].</Text>}
      <Text size="xs" c="dimmed">phonopy chooses the displaced supercells by symmetry (the magnetic moments too); each is an SCF with
        forces on the supercell. Auto takes the smallest supercell whose atoms are far enough from their images, or one up to 25 %
        larger with more of the band path's labelled points on its q-grid (computed there rather than interpolated). For a layer
        (hBN, MoS₂) the LO-TO term is off with auto: phonopy's is the bulk one, while in 2D the LO and TO modes meet at Γ.</Text>
    </Stack>
  );
}

/** The dispersion as a Plotly figure: branches over the path, frequencies in `unit`, the labelled points as lines. */
export function dispersionFigure(p: QePhonons, unit: PhononUnit) {
  const d = p.dispersion!;
  const label = (l: string) => l.split("|").map((x) => (x === "G" || x === "Gamma" ? "Γ" : x)).join("|");
  const breaks = new Set(d.breaks ?? []);
  // a jump of the path (K|U): a gap (null) before the point where the path starts again
  const withGaps = <T,>(v: T[]): (T | null)[] => v.flatMap((val, i) => (breaks.has(i) ? [null, val] : [val]));
  const xs = withGaps(d.x);
  const data = d.branches.map((b, k) => ({ x: xs, y: withGaps(b.map((v) => fromCm1(v, unit))), type: "scatter", mode: "lines",
    name: `branch ${k + 1}`, showlegend: false, line: { color: "#2e213e", width: 1.4 },
    hovertemplate: `%{y:.2f} ${unit === "cm-1" ? "cm⁻¹" : unit}<extra></extra>` }));
  const layout = {
    xaxis: { tickvals: d.ticks.map((t) => t.x), ticktext: d.ticks.map((t) => label(t.label)), range: [d.x[0], d.x[d.x.length - 1]],
      gridcolor: GRID, zeroline: false },
    yaxis: { title: { text: `Frequency (${unit === "cm-1" ? "cm⁻¹" : unit})` }, gridcolor: GRID, zeroline: true },
    shapes: d.ticks.map((t) => ({ type: "line", xref: "x", yref: "paper", x0: t.x, x1: t.x, y0: 0, y1: 1,
      line: { color: "#898781", width: 1 } })),
    margin: { l: 60, r: 20, t: 20, b: 40 },
  };
  return { data, layout };
}

export function phononDosFigure(p: QePhonons, unit: PhononUnit) {
  const d = p.dos!;
  return {
    data: [{ x: d.total, y: d.frequencies_cm1.map((v) => fromCm1(v, unit)), type: "scatter", mode: "lines", name: "Total",
      fill: "tozerox", line: { color: "#2a78d6", width: 1.4 } }],
    layout: { xaxis: { title: { text: "DOS" }, gridcolor: GRID, rangemode: "tozero" },
      yaxis: { title: { text: `Frequency (${unit === "cm-1" ? "cm⁻¹" : unit})` }, gridcolor: GRID },
      margin: { l: 60, r: 20, t: 20, b: 40 } },
  };
}

const fmt = (v: number, unit: PhononUnit) => fromCm1(v, unit).toFixed(unit === "cm-1" ? 1 : 2);

/** A run's phonons: the dispersion (and the DOS beside it), Gamma, epsilon_inf, the Born charges. */
export function PhononsView({ jobId }: { jobId: string }) {
  const q = useQuery({ queryKey: ["qe-phonons", jobId], queryFn: () => qePhonons(jobId), staleTime: Infinity });
  const [unit, setUnit] = useState<PhononUnit>("cm-1");
  const [raw, setRaw] = useState(false);
  const p = q.data;
  const disp = useMemo(() => (p?.dispersion ? dispersionFigure(p, unit) : null), [p, unit]);
  const dos = useMemo(() => (p?.dos?.frequencies_cm1?.length ? phononDosFigure(p, unit) : null), [p, unit]);
  const g = p?.gamma;
  const gamma = (raw ? g?.raw_frequencies_cm1 : g?.frequencies_cm1) ?? [];
  const u = unit === "cm-1" ? "cm⁻¹" : unit;
  return (
    <Stack gap="xs" data-testid="phonons-view">
      <ErrorBox error={q.error} />
      {p && <Group justify="space-between">
        {p.method === "finite_displacement"
          ? <Text size="sm" data-testid="phonons-head">Phonons (finite displacements, phonopy) · supercell {p.supercell_atoms ?? "?"} atoms
            {" "}· {p.displacements ?? "?"} displaced supercell{p.displacements === 1 ? "" : "s"} ({p.displacement ?? 0.01} Å) ·
            force constants {p.force_constants ?? "?"} · LO-TO term {p.nac === "dfpt" ? "from ph.x at Γ" : p.nac === "given" ? "given" : "off"}</Text>
          : <Text size="sm" data-testid="phonons-head">Phonons (DFPT) · q-mesh {p.qmesh?.join(" × ") ?? "?"} ({p.q_irreducible ?? "?"} q-points) ·
            acoustic sum rule {p.asr}</Text>}
        <WrapChoice value={unit} onChange={(v) => setUnit(v as PhononUnit)} data={PHONON_UNITS} aria-label="Unit" />
      </Group>}
      {p?.imaginary && <Alert color="orange" p="xs" data-testid="phonons-imaginary">Imaginary modes away from Γ, down to
        {" "}{fmt(p.imaginary.min_cm1, unit)} {u}: the structure may not be at its minimum (relax it with tighter forces) or may be unstable.</Alert>}
      {disp && <SimpleGrid cols={{ base: 1, md: dos ? 2 : 1 }} spacing="xs" style={dos ? { gridTemplateColumns: "3fr 1fr" } : undefined}>
        <Plot data={disp.data} layout={disp.layout} height={420} />
        {dos && <Plot data={dos.data} layout={dos.layout} height={420} />}
      </SimpleGrid>}
      {g && <Stack gap={4} data-testid="phonons-gamma">
        <Group gap="xs">
          <Text size="sm" fw={600}>At Γ</Text>
          {g.asr_applied ? <Badge size="xs" color="teal">acoustic sum rule applied</Badge>
            : <Tooltip label="The path has no Γ point: these are ph.x's values, without the acoustic sum rule">
              <Badge size="xs" color="gray">ph.x's values</Badge></Tooltip>}
          {g.asr_applied && g.raw_frequencies_cm1 && <Switch size="xs" checked={raw}
            label={p?.method === "finite_displacement" ? "without the LO-TO term" : "ph.x's own (no sum rule)"}
            onChange={(e) => setRaw(e.currentTarget.checked)} />}
        </Group>
        <Text size="xs" data-testid="phonons-gamma-freqs">{gamma.map((v) => fmt(v, unit)).join(", ")} {u}</Text>
        {g.epsilon && <Text size="xs" data-testid="phonons-epsilon">ε∞: {g.epsilon.map((r) => `[${r.map((v) => v.toFixed(3)).join(", ")}]`).join(" ")}
          {" "}(mean of the diagonal {((g.epsilon[0][0] + g.epsilon[1][1] + g.epsilon[2][2]) / 3).toFixed(3)})</Text>}
        {g.born && g.born.length > 0 && <Table withTableBorder fz="xs" verticalSpacing={2} data-testid="phonons-born">
          <Table.Thead><Table.Tr><Table.Th>Atom</Table.Th><Table.Th>Born effective charge Z* (e), rows x, y, z; charge-neutrality sum rule applied</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>{g.born.map((b) => <Table.Tr key={b.atom}><Table.Td>{b.atom}</Table.Td>
            <Table.Td>{b.Z.map((r) => `[${r.map((v) => v.toFixed(3)).join(", ")}]`).join(" ")}</Table.Td></Table.Tr>)}</Table.Tbody>
        </Table>}
      </Stack>}
      {p && p.method === "finite_displacement" && <Text size="xs" c="dimmed">Frequencies from phonopy's force constants. The run's
        figures (Download figures) hold the dispersion and the DOS; qe_phonopy.yaml holds phonopy's file with the force constants
        (phonopy reads it), qe_fd_forces.zip each displaced supercell's forces and SCF output.</Text>}
      {p && p.method !== "finite_displacement" && <Text size="xs" c="dimmed">Frequencies from the force constants (q2r.x, matdyn.x). The run's
        figures (Download figures) hold the dispersion and the DOS; qe_ph_dyn.zip holds ph.x's matrices and the force constants.</Text>}
    </Stack>
  );
}
