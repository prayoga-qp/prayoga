// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The views of property results (generic per view type): curves, bands (fat bands by weight, ⟨σz⟩ colours,
// comparison overlays), k-plane maps and tables; with the summary, warnings and notes.
import { Alert, Badge, Group, MultiSelect, SegmentedControl, Select, Stack, Table, Tabs, Text } from "@mantine/core";
import { useMemo, useRef, useState } from "react";
import { FreezePlotMenu, FreezeValueIcon, rangesFrom, useFreezeHere } from "../classes/FreezeHere";
import { Plot } from "../../components/Plot";
import { bandsFigure, curveFigure, engineTitle, linesFigure, mapFigure, type PropertyResult, type View } from "../../lib/properties";

type BandsView = Extract<View, { type: "bands" }>;

/** The view with only some of its bands (indices into each k-point's row): energies, weights and ⟨σz⟩ alike. */
export function pickBands(v: BandsView, keep: number[]): BandsView {
  const pick = (E: number[][]) => E.map((row) => keep.map((b) => row[b]));
  return { ...v, energies: pick(v.energies), ...(v.band_index ? { band_index: keep.map((b) => v.band_index![b]) } : {}),
    ...(v.weights ? { weights: Object.fromEntries(Object.entries(v.weights).map(([g, w]) => [g, pick(w)])) } : {}),
    ...(v.spin_z ? { spin_z: pick(v.spin_z) } : {}) };
}

function BandsPlot({ views, viewId }: { views: BandsView[]; viewId?: string }) {
  const freezing = !!useFreezeHere() && !!viewId && views.length === 1;
  const ranges = useRef<{ x_range?: number[]; y_range?: number[] }>({});
  const groups = Object.keys(views[0].weights ?? {});
  const spin = !!views[0].spin_z;
  const [mode, setMode] = useState<string>("plain");
  const [group, setGroup] = useState<string | null>(groups[0] ?? null);
  const nb = views[0].energies[0]?.length ?? 0;
  const [shown, setShown] = useState<string[]>([]);              // none chosen: all bands
  const keep = useMemo(() => shown.map(Number).sort((a, b) => a - b), [shown]);
  const drawn = useMemo(() => (views.length === 1 && keep.length ? [pickBands(views[0], keep)] : views), [views, keep]);
  const fig = useMemo(() => bandsFigure(drawn, mode === "weights" && group ? { group } : mode === "spin" ? { spin: true } : undefined),
    [drawn, mode, group]);
  const modes = [{ value: "plain", label: "Bands" }, ...(groups.length ? [{ value: "weights", label: "Weights" }] : []),
    ...(spin ? [{ value: "spin", label: "⟨σz⟩" }] : [])];
  const bandLabel = (b: number) => `band ${(views[0].band_index?.[b] ?? b + 1)}`;
  const state = () => ({ ...ranges.current, ...(keep.length ? { bands: keep } : {}),
    ...(mode !== "plain" ? { mode, ...(mode === "weights" && group ? { group } : {}) } : {}) });
  return (
    <Stack gap={4}>
      {views.length === 1 && (modes.length > 1 || nb > 1) && (
        <Group gap="xs" align="flex-end">
          {modes.length > 1 && <SegmentedControl size="xs" value={mode} onChange={setMode} data={modes} />}
          {mode === "weights" && <Select size="xs" w={160} data={groups} value={group} onChange={setGroup} allowDeselect={false} />}
          {nb > 1 && <MultiSelect size="xs" w={260} placeholder="Bands shown: all" data-testid="bands-shown" clearable
            data={Array.from({ length: nb }, (_, b) => ({ value: String(b), label: bandLabel(b) }))} value={shown} onChange={setShown} />}
        </Group>
      )}
      {freezing && <Group justify="flex-end"><FreezePlotMenu body={() => ({ view_id: viewId, view_state: state() })} /></Group>}
      <Plot data={fig.data} layout={fig.layout} height={420} onRelayout={(u) => { ranges.current = rangesFrom(u, ranges.current); }} />
    </Stack>
  );
}

function ViewPanel({ v, viewId }: { v: View; viewId?: string }) {
  const fig = useMemo(() => (v.type === "curve" ? curveFigure(v) : v.type === "map" ? mapFigure(v)
    : v.type === "lines" ? linesFigure(v) : null), [v]);
  const freezing = !!useFreezeHere() && !!viewId;
  const state = useRef<{ x_range?: number[]; y_range?: number[]; series?: string[] }>({});
  if (v.type === "bands") return <BandsPlot views={[v]} viewId={viewId} />;
  if (v.type === "table")
    return (
      <Table fz="xs" withTableBorder striped data-testid="result-table">
        <Table.Thead><Table.Tr>{v.headers.map((h) => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
        <Table.Tbody>{v.rows.map((r, i) => <Table.Tr key={i}>{r.map((c, j) => <Table.Td key={j}>
          <Group gap={2} wrap="nowrap">{String(c)}{freezing && typeof c === "number" && (
            <FreezeValueIcon label={`${v.headers[j] ?? "value"} (row ${i + 1})`} testId={`freeze-cell-${i}-${j}`}
              body={() => ({ table_id: viewId, row: i, column: j })} />)}</Group></Table.Td>)}</Table.Tr>)}</Table.Tbody>
      </Table>
    );
  if (!fig) return null;
  const series = v.type === "curve" ? v.series.map((s) => s.name) : [];
  return (
    <Stack gap={2}>
      {freezing && v.type !== "map" && v.type !== "lines" && <Group justify="flex-end"><FreezePlotMenu body={() => ({ view_id: viewId,
        view_state: state.current })} /></Group>}
      <Plot data={fig.data} layout={fig.layout} height={v.type === "map" || v.type === "lines" ? 480 : 400}
        onRelayout={(u) => { state.current = { ...rangesFrom(u, state.current), ...(state.current.series ? { series: state.current.series } : {}) }; }}
        onVisible={(names) => {
          const shown = series.filter((n) => names.includes(n));
          const next = { ...state.current };
          if (shown.length && shown.length < series.length) next.series = shown; else delete next.series;
          state.current = next;
        }} />
    </Stack>
  );
}

/** The views of one result: overlay bands views (model comparison) are drawn together. */
export function groupViews(views: View[]): { title: string; views: View[] }[] {
  const overlay = views.filter((v) => v.type === "bands" && v.overlay) as BandsView[];
  const rest = views.filter((v) => !(v.type === "bands" && v.overlay));
  return [...(overlay.length ? [{ title: "Bands", views: overlay as View[] }] : []), ...rest.map((v) => ({ title: v.title, views: [v] }))];
}

export function PropertyResultView({ r }: { r: PropertyResult }) {
  const groups = groupViews(r.views);
  const here = useFreezeHere();
  const idOf = (v: View) => (here?.prefix !== undefined ? `view:${here.prefix}:${r.views.indexOf(v)}` : undefined);
  return (
    <Stack gap="xs" data-testid="property-result">
      {r.warnings.map((w) => <Alert key={w} color="yellow" p="xs"><Text size="xs">{w}</Text></Alert>)}
      {groups.length === 1 ? <Body g={groups[0]} idOf={idOf} /> : (
        <Tabs defaultValue="0">
          <Tabs.List>{groups.map((g, i) => <Tabs.Tab key={i} value={String(i)}>{short(g.title)}</Tabs.Tab>)}</Tabs.List>
          {groups.map((g, i) => <Tabs.Panel key={i} value={String(i)} pt="xs"><Body g={g} idOf={idOf} /></Tabs.Panel>)}
        </Tabs>
      )}
      {r.summary.length > 0 && (
        <Table fz="xs" withTableBorder data-testid="result-summary">
          <Table.Tbody>{r.summary.map(([a, b], j) => <Table.Tr key={a}><Table.Td>{a}</Table.Td><Table.Td><Group gap={4} wrap="nowrap">{b}
            {here?.prefix !== undefined && /^\s*[-+−]?\d/.test(String(b)) && <FreezeValueIcon label={a} testId={`freeze-summary-${j}`}
              body={() => ({ path: `${here.prefix}.summary[${j}]` })} />}</Group></Table.Td></Table.Tr>)}</Table.Tbody>
        </Table>
      )}
      <SymmetryCheckView r={r} />
      {r.notes.map((n) => <Text key={n} size="xs" c="dimmed">{n}</Text>)}
      <Text size="xs" c="dimmed">{r.calculator.title} v{r.calculator.version} · {engineTitle(r.engine)} engine{versionOf(r)} · {r.seconds} s ·
        {" "}{String(r.model.orbitals)} orbitals{r.model.spinful ? " (spinful)" : ""}</Text>
    </Stack>
  );
}

function Body({ g, idOf }: { g: { views: View[] }; idOf: (v: View) => string | undefined }) {
  if (g.views.length > 1) return <BandsPlot views={g.views as BandsView[]} />;
  return <ViewPanel v={g.views[0]} viewId={idOf(g.views[0])} />;
}

const versionOf = (r: PropertyResult) => {
  const v = r.engine !== "native" ? r.versions?.[r.engine] : "";
  return v ? ` ${v}` : "";
};

const short = (t: string) => (t.length > 40 ? `${t.slice(0, 38)}…` : t);

/** engine_info.symmetry_check of an unsymmetrised WannierBerri AHC / SHC (route w90): the components the run's
 *  magnetic group forbids and how large they came out, next to the allowed ones (engines/wb_diagnostics.py). */
export interface SymmetryCheck {
  checked: boolean; why_not?: string; kind?: "ahc" | "shc"; group?: string; operations?: number; primed?: number;
  moments_from?: string; rule?: string; assumption?: string; allowed?: string[]; forbidden?: string[];
  max_forbidden?: { value: number; component: string; efermi: number } | null; allowed_scale?: number;
  at_fermi?: { efermi: number; max_forbidden: number; allowed_scale: number; residual: number };
  residual?: { value: number; efermi: number }; ratio?: number | null; flagged?: boolean;
  other_group?: { moments_from: string; group?: string; same?: boolean; forbidden?: string[]; error?: string };
  mag_symprec_muB?: number;
  /** the warning looks only at |E − E_F| <= half_width_eV and the recipe's check energies (judge) */
  window?: { half_width_eV: number; energies_eV: number[]; points: number };
  in_window?: WindowPart | null; outside_window?: WindowPart | null; note_outside?: boolean;
}

interface WindowPart { worst: number; efermi: number; allowed_scale: number; component?: string; value?: number; over: boolean }

const unitOf = (r: PropertyResult) => (r.calculator.id === "geometric.shc" ? "(ħ/e) S/cm" : "S/cm");
const g3 = (x: number) => Number(x.toPrecision(3)).toString();
const ev = (x: number) => `${x >= 0 ? "+" : ""}${x.toFixed(3)} eV`;
const part = (q: WindowPart, u: string) => `largest ${g3(Math.abs(q.value ?? q.worst))} ${u}${q.component ? ` (${q.component})` : ""} at E − E_F = ${ev(q.efermi)}, allowed up to ${g3(q.allowed_scale)}`;

export function SymmetryCheckView({ r }: { r: PropertyResult }) {
  const c = r.engine_info?.symmetry_check as SymmetryCheck | undefined;
  if (!c) return null;
  if (!c.checked) return <Text size="xs" c="dimmed" data-testid="symmetry-check">Symmetry check not made: {c.why_not}</Text>;
  const u = unitOf(r);
  const mf = c.max_forbidden;
  return (
    <Stack gap={2} data-testid="symmetry-check">
      <Group gap="xs">
        <Text size="xs" fw={600}>Symmetry check</Text>
        <Badge size="xs" color={c.flagged ? "orange" : "green"} variant="light">
          {c.flagged ? "forbidden components large" : "forbidden components small"}{c.window ? ` within ±${c.window.half_width_eV} eV` : ""}</Badge>
      </Group>
      <Table fz="xs" withTableBorder>
        <Table.Tbody>
          <Table.Tr><Table.Td>magnetic group</Table.Td><Table.Td>{c.group} - from {c.moments_from}
            {c.other_group && c.other_group.same === false ? `; ${c.other_group.moments_from} give ${c.other_group.group}` : ""}</Table.Td></Table.Tr>
          <Table.Tr><Table.Td>forbidden</Table.Td><Table.Td>{(c.forbidden ?? []).length} of {(c.forbidden ?? []).length + (c.allowed ?? []).length} components
            {mf ? `; largest ${g3(Math.abs(mf.value))} ${u} (${mf.component} at E − E_F = ${mf.efermi >= 0 ? "+" : ""}${mf.efermi.toFixed(3)} eV)` : ""}
            {c.at_fermi ? `; at E_F ${g3(c.at_fermi.max_forbidden)}` : ""}</Table.Td></Table.Tr>
          <Table.Tr><Table.Td>allowed</Table.Td><Table.Td>up to {g3(c.allowed_scale ?? 0)} {u}
            {c.residual ? `; residual |σ − Pσ| up to ${g3(c.residual.value)}` : ""}</Table.Td></Table.Tr>
          {c.window && <Table.Tr><Table.Td>warning window</Table.Td><Table.Td>±{c.window.half_width_eV} eV around E_F
            {c.window.energies_eV.length ? ` and ${c.window.energies_eV.map(ev).join(", ")}` : ""}
            {c.in_window ? `: ${part(c.in_window, u)}` : ": no grid point in it"}</Table.Td></Table.Tr>}
          {c.note_outside && c.outside_window && <Table.Tr><Table.Td>outside the window</Table.Td><Table.Td>
            {part(c.outside_window, u)} (a note, not a warning)</Table.Td></Table.Tr>}
        </Table.Tbody>
      </Table>
      <Text size="xs" c="dimmed">{c.rule}{c.assumption ? ` Covers the ${c.assumption}.` : ""}</Text>
    </Stack>
  );
}
