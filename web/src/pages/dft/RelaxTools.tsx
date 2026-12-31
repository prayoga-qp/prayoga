// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The Relaxation tab of the DFT form (P1, 20 Dec 2026): relax the atoms (pw.x relax) or the atoms and the cell
// (vc-relax) before the SCF - the thresholds, the cell block, tstress / tprnfor and two presets (standard, phonon-grade).
// Everything here is the recipe's own `relax` field (prayoga_dft.qe; RECIPES.md): the form only writes it.
import { Alert, Button, Checkbox, Group, SegmentedControl, Select, SimpleGrid, Stack, Text, TextInput, Tooltip } from "@mantine/core";
import { formatNumber, NumberField, parseNumber } from "../../components/NumberField";
import { useEffect, useState } from "react";
import { CELL_DEFAULTS, CELL_DOFREE, controlFlag, getIn, relaxCellOf, relaxModeOf, relaxOf, RELAX_DEFAULTS, RELAX_PRESETS,
  withControlFlag, withRelax, withRelaxFields, withRelaxMode, withRelaxPreset, withScfPreset, type RelaxMode, type RelaxPreset, type Recipe,
  type ScfMode } from "../../lib/qe";
import { parseAtoms } from "./DefectTools";

/** A positive number typed as text (1e-5 and 0.00001 alike); undefined when empty or not a positive number. */
export function positive(text: string): number | undefined {
  const x = parseNumber(text);
  return x !== null && x > 0 ? x : undefined;
}

/** A threshold as people write it: 1e-5 rather than 0.00001. */
export const sci = (x: number): string => formatNumber(x);

/** A threshold field (NumberField, positive; empty = the default shown as the placeholder). */
function SciField({ label, value, fallback, onValue, testId, description }: {
  label: string; value: number | undefined; fallback: number; onValue: (x: number | undefined) => void; testId: string; description?: string;
}) {
  return (
    <NumberField size="xs" label={label} placeholder={`${fallback} (default)`} value={value ?? ""} description={description} positive
      data-testid={testId} onChange={(v) => { const x = v === "" ? undefined : v; if (x !== value) onValue(x); }} />
  );
}

/** The tab for a run from an earlier SCF (P2): that run's (relaxed) structure is used as it is - no relaxation here;
 * a continued SCF may still be tightened (the presets' SCF part) and print forces / stress. */
function FromScfRelaxation({ recipe, onChange, scfFrom }: { recipe: Recipe; onChange: (r: Recipe) => void; scfFrom: ScfMode }) {
  return (
    <Stack gap="sm" data-testid="relaxation-tab">
      <Alert color="grape" p="xs" data-testid="relax-from-scf">
        This run starts from an earlier run's SCF: it uses that run's structure (the relaxed one, if it relaxed) as it is - no relaxation
        here. To relax again, use "Run with its own SCF" (or "Relax again from here" on the relaxed run).
        {recipe.relax != null && <Group mt={6}><Button size="compact-xs" color="grape" variant="light" data-testid="relax-remove"
          onClick={() => onChange(withRelax(recipe, null))}>Remove the relaxation from this recipe</Button>
          <Text size="xs" c="dimmed">the recipe still has one (e.g. edited in the YAML): the server refuses it with an earlier SCF</Text></Group>}
      </Alert>
      {scfFrom === "continue" && <>
        <Group gap="xs" align="flex-start">
          {(Object.keys(RELAX_PRESETS) as RelaxPreset[]).map((k) => (
            <Button key={k} size="xs" variant="light" onClick={() => onChange(withScfPreset(recipe, k))} data-testid={`scf-preset-${k}`}>
              SCF: {RELAX_PRESETS[k].label}</Button>
          ))}
          <Text size="xs" c="dimmed" maw={520}>Only the SCF's threshold (conv_thr): Standard 1e-8 Ry per atom, Phonon-grade 1e-12 Ry - the
            continued SCF converges to it from the earlier density.</Text>
        </Group>
        <Stack gap={4}>
          <Text size="sm" fw={600}>Forces and stress of the SCF</Text>
          <Group gap="md">
            <Checkbox size="xs" label="Forces (tprnfor)" checked={controlFlag(recipe, "tprnfor")} data-testid="relax-tprnfor"
              onChange={(e) => onChange(withControlFlag(recipe, "tprnfor", e.currentTarget.checked))} />
            <Checkbox size="xs" label="Stress (tstress)" checked={controlFlag(recipe, "tstress")} data-testid="relax-tstress"
              onChange={(e) => onChange(withControlFlag(recipe, "tstress", e.currentTarget.checked))} />
          </Group>
          <Text size="xs" c="dimmed">pw.x prints the forces and the stress after the continued SCF: a check that the relaxed structure is at
            its minimum, e.g. before phonons.</Text>
        </Stack>
      </>}
    </Stack>
  );
}

export function RelaxationPanel({ recipe, onChange, scfFrom }: {
  recipe: Recipe; onChange: (r: Recipe) => void;
  /** a run from an earlier SCF (P2): no relaxation; with "continue" the SCF's threshold and forces / stress only */
  scfFrom?: ScfMode | null;
}) {
  if (scfFrom) return <FromScfRelaxation recipe={recipe} onChange={onChange} scfFrom={scfFrom} />;
  const mode = relaxModeOf(recipe);
  const rel = relaxOf(recipe) ?? {};
  const cell = relaxCellOf(recipe);
  const nat = (recipe.structure?.atoms ?? []).length;
  const [fixedText, setFixedText] = useState((rel.fixed ?? []).join(", "));
  useEffect(() => { setFixedText((relaxOf(recipe)?.fixed ?? []).join(", ")); }, [JSON.stringify(relaxOf(recipe)?.fixed ?? [])]);
  const fixed = parseAtoms(fixedText, nat);
  const set = (patch: Parameters<typeof withRelaxFields>[1]) => onChange(withRelaxFields(recipe, patch));
  const setCell = (patch: Parameters<typeof withRelaxFields>[2]) => onChange(withRelaxFields(recipe, {}, patch));
  const conv = Number(getIn(recipe, ["electrons", "conv_thr"]));
  return (
    <Stack gap="sm" data-testid="relaxation-tab">
      <Text size="xs" c="dimmed">Before the SCF, pw.x moves the atoms (BFGS) until every force is below the threshold - and with the cell,
        also the cell until the pressure is the target. The SCF, the bands and the density of states then use the relaxed structure;
        the run shows how far each atom moved, and the relaxed structure can start the next run.</Text>
      <SegmentedControl size="xs" value={mode} data-testid="relax-mode"
        onChange={(m) => onChange(withRelaxMode(recipe, m as RelaxMode))}
        data={[{ value: "off", label: "No relaxation" }, { value: "relax", label: "Atoms (relax)" },
          { value: "vc-relax", label: "Atoms and cell (vc-relax)" }]} />
      {mode !== "off" && <>
        <Group gap="xs" align="flex-start">
          {(Object.keys(RELAX_PRESETS) as RelaxPreset[]).map((k) => (
            <Tooltip key={k} label={RELAX_PRESETS[k].about} multiline w={360}>
              <Button size="xs" variant="light" onClick={() => onChange(withRelaxPreset(recipe, k))} data-testid={`relax-preset-${k}`}>
                {RELAX_PRESETS[k].label}</Button>
            </Tooltip>
          ))}
          <Text size="xs" c="dimmed" maw={520}>Presets fill the thresholds below. <b>Phonon-grade</b> (for phonons by DFPT or finite
            displacements): forces below 1e-5 Ry/bohr, energy 1e-6 Ry, SCF conv_thr 1e-12 Ry (written to pw.x as given), the
            pressure within 0.1 kbar for a cell relaxation.</Text>
        </Group>
        <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="xs">
          <SciField label="Forces below (Ry/bohr)" value={rel.forc_conv_thr} fallback={RELAX_DEFAULTS.forc_conv_thr} testId="relax-forc"
            description="1e-3 usual · 1e-5 for phonons" onValue={(x) => set({ forc_conv_thr: x })} />
          <SciField label="Energy change below (Ry)" value={rel.etot_conv_thr} fallback={RELAX_DEFAULTS.etot_conv_thr} testId="relax-etot"
            description="between two BFGS steps" onValue={(x) => set({ etot_conv_thr: x })} />
          <NumberField size="xs" label="At most steps (nstep)" value={rel.nstep ?? ""} placeholder={`${RELAX_DEFAULTS.nstep} (default)`}
            min={1} max={300} allowDecimal={false} data-testid="relax-nstep"
            onChange={(v) => set({ nstep: typeof v === "number" ? v : undefined })} />
        </SimpleGrid>
        <TextInput size="xs" w={260} label="Hold these atoms fixed (numbers)" placeholder="e.g. 1, 5-8 (none: all move)" value={fixedText}
          error={fixed === null ? `atom numbers 1 … ${nat}` : undefined} data-testid="relax-fixed"
          onChange={(e) => setFixedText(e.currentTarget.value)}
          onBlur={() => fixed !== null && JSON.stringify(fixed) !== JSON.stringify(rel.fixed ?? []) && set({ fixed: fixed.length ? fixed : undefined })} />
        {rel.free_radius != null && <Text size="xs" c="dimmed">Atoms farther than {rel.free_radius} Å from the defect's centre are held fixed too
          (set in the Defects tab).</Text>}
      </>}
      {mode === "vc-relax" && cell && (
        <Stack gap={6} data-testid="relax-cell-block">
          <Text size="sm" fw={600}>The cell</Text>
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
            <Select size="xs" label="What may change (cell_dofree)" data={CELL_DOFREE} allowDeselect={false} searchable
              value={cell.cell_dofree ?? CELL_DEFAULTS.cell_dofree} data-testid="relax-cell-dofree"
              onChange={(v) => v && setCell({ cell_dofree: v === CELL_DEFAULTS.cell_dofree ? undefined : v })} />
            <NumberField size="xs" label="Target pressure (kbar)" value={cell.press ?? CELL_DEFAULTS.press} step={1} decimalScale={3}
              data-testid="relax-press" onChange={(v) => setCell({ press: typeof v === "number" && v !== 0 ? v : undefined })} />
            <SciField label="Pressure within (kbar)" value={cell.press_conv_thr} fallback={CELL_DEFAULTS.press_conv_thr}
              testId="relax-press-conv" description="0.5 usual · 0.1 for phonons" onValue={(x) => setCell({ press_conv_thr: x })} />
            <NumberField size="xs" label="cell_factor" value={cell.cell_factor ?? CELL_DEFAULTS.cell_factor} min={1} max={10} step={0.5}
              decimalScale={2} description="pw.x sizes its tables for a cell this much larger; raise it if pw.x stops on a large change"
              data-testid="relax-cell-factor"
              onChange={(v) => setCell({ cell_factor: typeof v === "number" && v !== CELL_DEFAULTS.cell_factor ? v : undefined })} />
          </SimpleGrid>
          <Text size="xs" c="dimmed">Layers and slabs: 2Dxy keeps the vacuum. A cell relaxation feels the Pulay stress at low cutoffs: use about
            1.3 × the files' suggested ecutwfc (the checks say when it is lower), and a tight SCF.</Text>
        </Stack>
      )}
      <Stack gap={4}>
        <Text size="sm" fw={600}>Forces and stress of the SCF</Text>
        <Group gap="md">
          <Checkbox size="xs" label="Forces (tprnfor)" checked={controlFlag(recipe, "tprnfor")} data-testid="relax-tprnfor"
            onChange={(e) => onChange(withControlFlag(recipe, "tprnfor", e.currentTarget.checked))} />
          <Checkbox size="xs" label="Stress (tstress)" checked={controlFlag(recipe, "tstress")} data-testid="relax-tstress"
            onChange={(e) => onChange(withControlFlag(recipe, "tstress", e.currentTarget.checked))} />
        </Group>
        <Text size="xs" c="dimmed">pw.x prints the forces on the atoms and the stress of the cell after the SCF (in the SCF output): a check that
          the structure is at its minimum, e.g. before phonons. A relaxation computes them anyway.</Text>
      </Stack>
      {mode !== "off" && conv > 0 && conv > 1e-8 * Math.max(1, nat) && (
        <Alert color="orange" p="xs" data-testid="relax-conv-hint">SCF conv_thr {sci(conv)} Ry is loose for forces: a preset tightens it (Standard
          1e-8 Ry per atom, Phonon-grade 1e-12 Ry).</Alert>
      )}
    </Stack>
  );
}
