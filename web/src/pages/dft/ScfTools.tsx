// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The QE recipe's SCF tab (1.0.1): accuracy (conv_thr), mixing (electrons.mixing_beta; extra.electrons.mixing_mode,
// mixing_ndim), diagonalisation (extra.electrons.diagonalization) and the convergence ladder (recipe field
// convergence), with presets. It edits the same recipe the YAML tab shows; these are settings only, so a run from an
// earlier SCF stays linked (the server's check says when a recipe no longer matches that run).
import { Alert, Button, Group, SegmentedControl, SimpleGrid, Stack, Switch, Text, TextInput, Tooltip } from "@mantine/core";
import { useEffect, useState } from "react";
import { NumberField } from "../../components/NumberField";
import { getIn, setIn, type Recipe } from "../../lib/qe";

export const MIXING_MODES = ["plain", "TF", "local-TF"] as const;
export const DIAGONALIZATIONS = ["david", "cg", "ppcg"] as const;
export const LADDER_DEFAULT = { accept: [1e-8, 1e-7, 1e-6], max_iterations: 300, stall: { iterations: 40, factor: 10 } };

const num = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : typeof v === "string"
  && v.trim() !== "" && Number.isFinite(Number(v.replace(/[dD]/, "e"))) ? Number(v.replace(/[dD]/, "e")) : undefined);

/** extra.electrons.<key> set (or removed with undefined), an empty extra.electrons / extra left out. */
export function withExtraElectrons(r: Recipe, key: string, value: unknown): Recipe {
  let out = setIn(r, ["extra", "electrons", key], value);
  if (out.extra?.electrons && Object.keys(out.extra.electrons).length === 0) out = setIn(out, ["extra", "electrons"], undefined);
  if (out.extra && Object.keys(out.extra).length === 0) out = setIn(out, ["extra"], undefined);
  return out;
}

/** The ladder's accept levels as typed ("1e-8, 1e-7, 1e-6") -> numbers, or null when one is not a number. */
export function parseLevels(text: string): number[] | null {
  const parts = text.split(/[,\s;]+/).filter(Boolean);
  const vals = parts.map((p) => num(p));
  return parts.length && vals.every((v) => v !== undefined && v > 0) ? (vals as number[]) : null;
}

export type ScfPreset = "default" | "magnetic" | "slab";
export const SCF_PRESETS: Record<ScfPreset, { label: string; about: string }> = {
  default: { label: "Default", about: "pw.x's own mixing (Broyden, beta 0.7, plain) and Davidson; no convergence ladder. conv_thr stays." },
  magnetic: { label: "Magnetic / spin-orbit", about: "mixing_beta 0.1, mixing_ndim 12, the ladder accepting 1e-8 / 1e-7 / 1e-6 Ry: "
    + "magnetic metals and spin-orbit runs often sit on a noise floor above conv_thr." },
  slab: { label: "Slab / interface", about: "mixing_mode local-TF, mixing_beta 0.2: cells with vacuum or two materials (slabs, "
    + "interfaces, junctions), where plain mixing sloshes charge back and forth." },
};

/** The recipe with a preset's SCF settings (the fields it does not name are left out: pw.x's defaults). */
export function withScfPreset(r: Recipe, preset: ScfPreset): Recipe {
  let out = setIn(r, ["electrons", "mixing_beta"], undefined);
  for (const k of ["mixing_mode", "mixing_ndim", "diagonalization"]) out = withExtraElectrons(out, k, undefined);
  out = setIn(out, ["convergence"], undefined);
  if (preset === "magnetic") {
    out = setIn(out, ["electrons", "mixing_beta"], 0.1);
    out = withExtraElectrons(out, "mixing_ndim", 12);
    out = setIn(out, ["convergence"], { accept: [...LADDER_DEFAULT.accept] });
    const thr = num(getIn(out, ["electrons", "conv_thr"]));
    if (thr === undefined || thr >= 1e-8) out = setIn(out, ["electrons", "conv_thr"], 1e-9);   // below every level
  } else if (preset === "slab") {
    out = setIn(out, ["electrons", "mixing_beta"], 0.2);
    out = withExtraElectrons(out, "mixing_mode", "local-TF");
  }
  if (out.electrons && Object.keys(out.electrons).length === 0) out = setIn(out, ["electrons"], undefined);
  return out;
}

/** The convergence ladder on (the default levels above conv_thr) or off. */
export function withLadder(r: Recipe, on: boolean): Recipe {
  if (!on) return setIn(r, ["convergence"], undefined);
  const thr = num(getIn(r, ["electrons", "conv_thr"])) ?? 1e-10;
  let levels = LADDER_DEFAULT.accept.filter((x) => x > thr);
  if (!levels.length) levels = [thr * 10, thr * 100, thr * 1000].filter((x) => x <= 1e-4);
  return setIn(r, ["convergence"], { accept: levels });
}

export function ScfPanel({ recipe, onChange }: { recipe: Recipe; onChange: (r: Recipe) => void }) {
  const set = (path: (string | number)[], v: unknown) => onChange(setIn(recipe, path, v));
  const ext = (k: string, v: unknown) => onChange(withExtraElectrons(recipe, k, v));
  const lad = recipe.convergence as { accept?: number[]; max_iterations?: number; stall?: { iterations?: number; factor?: number } } | undefined;
  const levelsOf = (l: typeof lad) => (l?.accept ?? []).map((x) => (Number(x) < 1e-3 ? Number(x).toExponential() : String(Number(x)))).join(", ");
  const [levels, setLevels] = useState(levelsOf(lad));
  useEffect(() => {          // the recipe changed elsewhere (a preset, the YAML tab): follow it, not while typing the same
    if (JSON.stringify(parseLevels(levels)) !== JSON.stringify(lad?.accept ?? null)) setLevels(levelsOf(lad));
  }, [JSON.stringify(lad?.accept ?? null)]);
  const parsed = parseLevels(levels);
  const mode = getIn(recipe, ["extra", "electrons", "mixing_mode"]) ?? "plain";
  const diag = getIn(recipe, ["extra", "electrons", "diagonalization"]) ?? "david";
  return (
    <Stack gap="sm" data-testid="scf-tab">
      <Group gap="xs">
        {(Object.keys(SCF_PRESETS) as ScfPreset[]).map((k) => (
          <Tooltip key={k} label={SCF_PRESETS[k].about} multiline w={360}>
            <Button size="xs" variant="light" onClick={() => onChange(withScfPreset(recipe, k))} data-testid={`scf-preset-${k}`}>
              {SCF_PRESETS[k].label}</Button>
          </Tooltip>
        ))}
      </Group>
      <Text size="sm" fw={600}>Accuracy</Text>
      <NumberField size="xs" w={200} label="conv_thr (Ry)" positive data-testid="qe-conv-thr"
        description="The SCF stops when its estimated accuracy is below this"
        value={num(getIn(recipe, ["electrons", "conv_thr"])) ?? ""}
        onChange={(v) => set(["electrons", "conv_thr"], v === "" ? undefined : v)} />
      <Text size="sm" fw={600}>Mixing</Text>
      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="xs">
        <NumberField size="xs" label="mixing_beta" data-testid="scf-mixing-beta" min={0.01} max={1} step={0.05} decimalScale={3}
          description="Lower (0.1-0.2) for magnets and spin-orbit runs"
          value={num(getIn(recipe, ["electrons", "mixing_beta"])) ?? ""}
          onChange={(v) => set(["electrons", "mixing_beta"], v === "" ? undefined : v)} />
        <Stack gap={2}>
          <Text size="xs" fw={500}>mixing_mode</Text>
          <SegmentedControl size="xs" value={String(mode)} data-testid="scf-mixing-mode" data={[...MIXING_MODES]}
            onChange={(m) => ext("mixing_mode", m === "plain" ? undefined : m)} />
          <Text size="xs" c="dimmed">local-TF for slabs, interfaces and junctions</Text>
        </Stack>
        <NumberField size="xs" label="mixing_ndim" data-testid="scf-mixing-ndim" integer min={2} max={20}
          description="Iterations kept by the mixer (pw.x 8; 12 for hard cases)"
          value={num(getIn(recipe, ["extra", "electrons", "mixing_ndim"])) ?? ""}
          onChange={(v) => ext("mixing_ndim", v === "" ? undefined : v)} />
      </SimpleGrid>
      <Text size="sm" fw={600}>Diagonalisation</Text>
      <SegmentedControl size="xs" w={260} value={String(diag)} data-testid="scf-diagonalization" data={[...DIAGONALIZATIONS]}
        onChange={(d) => ext("diagonalization", d === "david" ? undefined : d)} />
      <Group gap="xs" align="center">
        <Text size="sm" fw={600}>Convergence ladder</Text>
        <Switch size="xs" checked={!!lad} data-testid="scf-ladder" onChange={(e) => onChange(withLadder(recipe, e.currentTarget.checked))}
          label={lad ? "on" : "off"} />
      </Group>
      {lad ? <>
        <Alert color="gray" p="xs">An SCF that stops improving above conv_thr is stopped and accepted at the tightest of these levels
          its accuracy reaches: the run then succeeds above conv_thr, with a warning and its energy as mean ± std over the tail.</Alert>
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xs">
          <TextInput size="xs" label="Accept levels (Ry)" data-testid="scf-ladder-accept" value={levels}
            error={parsed ? undefined : "numbers, e.g. 1e-8, 1e-7, 1e-6"}
            onChange={(e) => {
              const t = e.currentTarget.value;
              setLevels(t);
              const p = parseLevels(t);
              if (p) set(["convergence", "accept"], p);
            }} />
          <NumberField size="xs" label="max_iterations" data-testid="scf-ladder-max" integer min={10} max={2000}
            value={num(lad.max_iterations) ?? ""} description="pw.x's electron_maxstep; default 300"
            onChange={(v) => set(["convergence", "max_iterations"], v === "" ? undefined : v)} />
          <NumberField size="xs" label="Stall window (iterations)" data-testid="scf-ladder-stall-iterations" integer min={10}
            value={num(lad.stall?.iterations) ?? ""} description="default 40"
            onChange={(v) => onChange(setIn(recipe, ["convergence", "stall"], v === "" && lad.stall?.factor == null ? undefined
              : { ...(lad.stall ?? {}), iterations: v === "" ? undefined : v }))} />
          <NumberField size="xs" label="Stall factor" data-testid="scf-ladder-stall-factor" min={1.1} step={1}
            value={num(lad.stall?.factor) ?? ""} description="not this many times better in the window: stalled (default 10)"
            onChange={(v) => onChange(setIn(recipe, ["convergence", "stall"], v === "" && lad.stall?.iterations == null ? undefined
              : { ...(lad.stall ?? {}), factor: v === "" ? undefined : v }))} />
        </SimpleGrid>
      </> : <Text size="xs" c="dimmed">Off: the SCF must reach conv_thr (or the run fails and keeps its density to continue from).</Text>}
    </Stack>
  );
}
