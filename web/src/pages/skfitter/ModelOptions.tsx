// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Step 2, SKFitter 1.1 / 1.1.1 options of the fit set-up: spin-orbit coupling per family or symmetry subshell
// (soc_orbitals), extra basis sites that are not atoms (extra_sites), magnetic site classes and the exchange splitting
// per class or tied to the class moments (site_classes, exchange incl. 1.1.2's "stoner", stoner_orbitals, moment_tol), the
// class table, the exchange per class and the moment advice of a built model, and the optimiser's gap weighting,
// overlap floor and tolerance. The server checks them (products/skfitter.py normalize_cfg / check_fit_options).
import { ActionIcon, Badge, Button, Checkbox, Group, Select, Stack, Table, Text, TextInput, Tooltip } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useState, type ReactNode } from "react";
import { addExtraSite, EXTRA_KPOINTS_DEFAULTS, newExtraLabel, removeExtraSite, socChoices, spinTexturePossible, toggleSoc,
  type Cfg, type DftResult, type ExchangeRow, type FitOptions, type ModelResult, type MomentAdvice } from "../../lib/skfitter";
import { WrapChoice } from "../../components/WrapChoice";

const N = ({ label, value, onChange, min, max, step, decimals, w, disabled, aria }: {
  label?: string; value: number | null | undefined; onChange: (v: number | null) => void; min?: number; max?: number;
  step?: number; decimals?: number; w?: number; disabled?: boolean; aria?: string;
}) => (
  <NumberField size="xs" label={label} aria-label={aria ?? label} value={value ?? ""} min={min} max={max} step={step ?? 1}
    decimalScale={decimals ?? 0} allowDecimal={!!decimals} w={w} disabled={disabled}
    onChange={(v) => onChange(typeof v === "number" ? v : null)} />
);

/** Which orbitals carry spin-orbit coupling: all p, d, f families (SKFitter's default), or a choice per element. */
export function SocOrbitalsPanel({ cfg, setCfg, family, elements }: {
  cfg: Cfg; setCfg: (p: Partial<Cfg>) => void; family: (o: string) => string; elements: string[];
}) {
  const chosen = !!cfg.soc_orbitals;
  const names = [...elements, ...Object.keys(cfg.extra_sites ?? {})];
  return (
    <Stack gap={4} data-testid="soc-orbitals">
      <Tooltip multiline w={360} openDelay={400} label={"By default every p, d and f family gets one λ (lambda_<El>_<family>). "
        + "Choose families or symmetry subshells instead: a listed subshell gets its own λ (lambda_Ir_d_t2g; between two listed subshells "
        + "lambda_Ir_d_eg_d_t2g), an element without an entry gets no spin-orbit term."}>
        <Checkbox size="xs" label="Choose which orbitals carry spin-orbit coupling (per family or symmetry subshell)" checked={chosen}
          onChange={(e) => setCfg({ soc_orbitals: e.currentTarget.checked
            ? Object.fromEntries(names.map((el) => [el, socChoices(cfg.orbital_config[el] ?? [], family).filter((x) => family(x) === x)])
              .filter(([, v]) => (v as string[]).length))
            : undefined })} />
      </Tooltip>
      {chosen && names.map((el) => {
        const opts = socChoices(cfg.orbital_config[el] ?? [], family);
        if (!opts.length) return null;
        return (
          <Group key={el} gap="md">
            <Text size="sm" fw={600} w={40}>{el}</Text>
            {opts.map((o) => (
              <Checkbox key={o} size="xs" label={o} aria-label={`λ ${el} ${o}`} checked={(cfg.soc_orbitals?.[el] ?? []).includes(o)}
                onChange={(e) => setCfg({ soc_orbitals: toggleSoc(cfg.soc_orbitals ?? {}, el, o, e.currentTarget.checked) })} />
            ))}
            {!(cfg.soc_orbitals?.[el] ?? []).length && <Text size="xs" c="dimmed">no spin-orbit term</Text>}
          </Group>
        );
      })}
    </Stack>
  );
}

/** Basis sites that are not atoms of the DFT run (e.g. an orbital in an oxygen vacancy): label, fractional position,
 *  and the label's orbitals (``orbitals`` draws the orbital picker of a label). */
export function ExtraSitesPanel({ cfg, setCfg, orbitals }: {
  cfg: Cfg; setCfg: (c: Cfg) => void; orbitals: (label: string, value: string[], onChange: (o: string[]) => void) => ReactNode;
}) {
  const sites = cfg.extra_sites ?? {};
  const [frac, setFrac] = useState(["0", "0", "0"]);
  const [label, setLabel] = useState("");
  const rows = Object.entries(sites).flatMap(([lab, list]) => list.map((f, i) => ({ lab, i, f })));
  const pos = frac.map(Number);
  const ok = pos.every((v) => Number.isFinite(v) && v >= -2 && v <= 2);
  const lab = label.trim() || newExtraLabel(cfg);
  return (
    <Stack gap={6} data-testid="extra-sites">
      <Text size="xs" c="dimmed">Orbitals centred where there is no atom - e.g. in the empty site of a vacancy (an F centre, an
        interstitial). They carry no electrons and no moment of their own, and get their own on-site energies and integrals
        (v_X_s-Ni_d_sds_0, …). The label must not be an element symbol. The lattice views do not draw them yet.</Text>
      {rows.length > 0 && (
        <Table verticalSpacing={1} fz="xs">
          <Table.Thead><Table.Tr><Table.Th>Label</Table.Th><Table.Th>Fractional position</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={`${r.lab}-${r.i}`}>
                <Table.Td>{r.lab}</Table.Td><Table.Td ff="monospace">({r.f.map((x) => x.toFixed(4)).join(", ")})</Table.Td>
                <Table.Td><ActionIcon size="xs" variant="subtle" color="red" aria-label={`remove ${r.lab} ${r.i + 1}`}
                  onClick={() => setCfg(removeExtraSite(cfg, r.lab, r.i))}>✕</ActionIcon></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      <Group gap={4} align="flex-end">
        <TextInput size="xs" w={70} label="Label" placeholder={newExtraLabel(cfg)} value={label} onChange={(e) => setLabel(e.currentTarget.value)} />
        {["f₁", "f₂", "f₃"].map((n, k) => (
          <TextInput key={n} size="xs" w={70} label={n} aria-label={`extra site ${n}`} value={frac[k]}
            onChange={(e) => { const v = [...frac]; v[k] = e.currentTarget.value; setFrac(v); }} />
        ))}
        <Button size="xs" variant="default" disabled={!ok} onClick={() => setCfg(addExtraSite(cfg, lab, pos))}>Add site</Button>
      </Group>
      {Object.keys(sites).map((l) => (
        <div key={l}>{orbitals(l, cfg.orbital_config[l] ?? [],
          (o) => setCfg({ ...cfg, orbital_config: { ...cfg.orbital_config, [l]: o } }))}</div>
      ))}
    </Stack>
  );
}

/** SKFitter 1.1.1 / 1.1.2: classes of sites from the moments; the exchange splitting for all sites, per class, or tied
 *  to the class moments (Stoner, Δ = I |m|) for the chosen families. ``compensated``: up = down bands with site
 *  moments - the model is magnetic only with site classes from the moments, so that choice is fixed on. */
export function SiteClassesPanel({ cfg, setCfg, magnetic, compensated = false }: { cfg: Cfg; setCfg: (p: Partial<Cfg>) => void;
  magnetic: boolean; compensated?: boolean }) {
  const byMoments = (cfg.site_classes ?? "structure") === "magnetic";
  const exchange = cfg.exchange ?? "global";
  const mags = Object.entries(cfg.magnetic_orbitals).filter(([, v]) => v.length > 0);
  const stoner = cfg.stoner_orbitals;
  const setExchange = (v: string) => setCfg(v === "stoner" ? { exchange: "stoner" }
    : { exchange: v as "global" | "class", stoner_orbitals: undefined });
  const toggleStoner = (el: string, x: string, on: boolean) => {
    // absent = every magnetic orbital; the first untick lists the rest explicitly
    const cur: Record<string, string[]> = stoner ?? Object.fromEntries(mags.map(([e, v]) => [e, [...v]]));
    const next = new Set(cur[el] ?? []);
    if (on) next.add(x); else next.delete(x);
    const out = { ...cur, [el]: [...next] };
    const all = mags.every(([e, v]) => v.every((f) => (out[e] ?? []).includes(f)));
    setCfg({ stoner_orbitals: all ? undefined : out });
  };
  return (
    <Stack gap={4} data-testid="site-classes">
      <Tooltip multiline w={380} openDelay={400} label={"Sites the crystal alone makes equivalent share one on-site energy (and one Δ). With the "
        + "moments included (the magnetic space group), sites with different moment sizes - the two sublattices of a ferrimagnet, Ni next to a "
        + "vacancy - get classes of their own, while antiferromagnetic up / down partners stay one class. Moments: the DFT run's."}>
        <Checkbox size="xs" disabled={!magnetic || (compensated && byMoments)} label="Site classes from the magnetic order (moments split equivalent sites)"
          checked={byMoments} onChange={(e) => setCfg({ site_classes: e.currentTarget.checked ? "magnetic" : "structure" })} />
      </Tooltip>
      {compensated && <Text size="xs" c="dimmed">A compensated magnet (identical up and down bands): the model is magnetic only with
        the site classes from the moments, so they stay on while magnetic orbitals are ticked (as in SKFitter's CLI).</Text>}
      {byMoments && (
        <Group gap="xs" align="flex-end">
          <N label="Moment tolerance (μB)" value={cfg.moment_tol ?? 0.05} min={0.001} max={5} step={0.01} decimals={3} w={150}
            onChange={(v) => setCfg({ moment_tol: v ?? 0.05 })} />
          <Text size="xs" c="dimmed" mb={6}>moments closer than this count as equal</Text>
        </Group>
      )}
      <Tooltip multiline w={380} openDelay={400} label={"Exchange splitting: one delta_spin_<El>_<family> for all sites of an element (global), one per "
        + "site class (delta_spin_orbit<n>_<El>_<family>), or Stoner: Δ of each class = I_<El>_<family> × |m| of the class (one I in eV/μB per "
        + "family, the class moments from the DFT run; SKFitter 1.1.2). Starting values written for the global name fill every class."}>
        <div>
          <Text size="xs" fw={500}>Exchange splitting Δ</Text>
          <WrapChoice disabled={!magnetic} value={exchange} onChange={setExchange} aria-label="Exchange splitting"
            data={[{ value: "global", label: "global" }, { value: "class", label: "per site class" },
              { value: "stoner", label: "Stoner: I × |m| per class" }]} />
        </div>
      </Tooltip>
      {exchange === "stoner" && mags.length > 0 && (
        <Stack gap={2} data-testid="stoner-orbitals">
          <Text size="xs" c="dimmed">Families that follow I × |m| (the others keep one global Δ):</Text>
          {mags.map(([el, fams]) => (
            <Group key={el} gap="sm">
              <Text size="xs" fw={600} w={28}>{el}</Text>
              {fams.map((x) => (
                <Checkbox key={x} size="xs" label={x} aria-label={`Stoner ${el} ${x}`}
                  checked={stoner == null || (stoner[el] ?? []).includes(x)}
                  onChange={(e) => toggleStoner(el, x, e.currentTarget.checked)} />
              ))}
            </Group>
          ))}
        </Stack>
      )}
      {exchange === "stoner" && mags.length === 0 && <Text size="xs" c="dimmed">Tick magnetic orbitals first.</Text>}
      {!magnetic && <Text size="xs" c="dimmed">For magnetic models only (spin-polarised DFT, site moments, or magnetic orbitals ticked).</Text>}
    </Stack>
  );
}

/** SKFitter 1.1.2's advice from the DFT site moments (skfitter info "Advice"): (a) site classes from the moments,
 *  (b) exchange per class or Stoner. */
export function MomentAdvicePanel({ advice }: { advice: MomentAdvice[] }) {
  if (!advice.length) return null;
  return (
    <Stack gap={2} data-testid="moment-advice">
      <Text size="xs" fw={600}>Advice from the site moments (SKFitter)</Text>
      {advice.map((a) => (
        <Text key={a.kind} size="xs" c={/already set/.test(a.text) ? "dimmed" : "orange"}>
          ({a.kind}) {a.text}. Moments (μB): {Object.entries(a.moments).slice(0, 12).map(([k, v]) => `${k} ${v >= 0 ? "+" : ""}${v.toFixed(2)}`).join(", ")}
          {Object.keys(a.moments).length > 12 ? ` (+${Object.keys(a.moments).length - 12} more)` : ""}
        </Text>
      ))}
    </Stack>
  );
}

/** The exchange splitting per magnetic class (SKFitter's exchange_table): mean |m| and Δ per family. */
export function ExchangeTable({ rows, title }: { rows: ExchangeRow[]; title: string }) {
  if (!rows.length) return null;
  const fams = [...new Set(rows.flatMap((r) => Object.keys(r.delta)))];
  return (
    <Stack gap={2} data-testid="exchange-table">
      <Text size="xs" fw={600}>{title}</Text>
      <Table verticalSpacing={1} fz="xs" withTableBorder>
        <Table.Thead><Table.Tr><Table.Th>Class</Table.Th><Table.Th>Element</Table.Th><Table.Th>Sites</Table.Th>
          <Table.Th>|m| (μB)</Table.Th>{fams.map((x) => <Table.Th key={x}>Δ {x} (eV)</Table.Th>)}</Table.Tr></Table.Thead>
        <Table.Tbody>
          {rows.map((r) => (
            <Table.Tr key={r.class}>
              <Table.Td>{r.class}</Table.Td><Table.Td>{r.element}</Table.Td>
              <Table.Td>{r.sites.length > 8 ? `${r.sites.length} sites` : r.sites.map((i) => i + 1).join(", ")}</Table.Td>
              <Table.Td>{r.moment == null ? "–" : r.moment.toFixed(3)}</Table.Td>
              {fams.map((x) => <Table.Td key={x}>{r.delta[x] == null ? "–" : r.delta[x].toFixed(3)}</Table.Td>)}
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  );
}

/** The site classes of a model built with magnetic site classes (one row per class). */
export function SiteClassTable({ model }: { model: ModelResult }) {
  const rows = model.info.site_classes ?? [];
  if (!rows.length) return null;
  const split = rows.filter((r, _i, all) => all.filter((o) => o.structure_class === r.structure_class).length > 1).length;
  return (
    <Stack gap={2} data-testid="site-class-table">
      <Text size="xs" fw={600}>Site classes from the magnetic order · exchange {model.info.exchange === "class" ? "per class"
        : model.info.exchange === "stoner" ? "Stoner (I × |m|)" : "global"}
        {split ? ` · ${split} classes split off a structural class` : ""}</Text>
      <Table verticalSpacing={1} fz="xs" withTableBorder>
        <Table.Thead><Table.Tr><Table.Th>Class</Table.Th><Table.Th>Element</Table.Th><Table.Th>Sites</Table.Th>
          <Table.Th>Moments (μB)</Table.Th><Table.Th>Structural class</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {rows.map((r) => (
            <Table.Tr key={r.class}>
              <Table.Td>{r.class}</Table.Td><Table.Td>{r.element}</Table.Td>
              <Table.Td>{r.sites.map((i) => i + 1).join(", ")}</Table.Td>
              <Table.Td>{r.moments.map((m) => m.toFixed(2)).join(", ")}</Table.Td>
              <Table.Td>{r.structure_class}{r.structure_class !== r.class ? <Badge ml={4} size="xs" variant="light">split</Badge> : null}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  );
}

/** Optimiser options of SKFitter 1.1: weighting of the gaps near E_F, overlap floor, tolerance. */
export function FitWeightsPanel({ opts, setOpts, nonOrthogonal }: {
  opts: FitOptions; setOpts: (p: Partial<FitOptions>) => void; nonOrthogonal: boolean;
}) {
  const gapOn = (opts.gap_weight ?? 0) > 0;
  return (
    <Stack gap={6} data-testid="fit-weights">
      <Group gap="xs" align="flex-end">
        <Tooltip multiline w={360} openDelay={400} label={"Adds the gaps between neighbouring fitted bands to the fit, each with the weight √weight · exp(−(E/window)²) · "
          + "scale / (gap + scale), E = the pair's energy from E_F: a gap much smaller than the scale counts with its absolute error, a "
          + "larger one with its relative error - what Berry curvature, AHC and SHC feel. Only gaps between “gaps from” and “to” count "
          + "(smaller ones are symmetry doublets). 0 = off."}>
          <Checkbox size="xs" mb={6} label="Weight the gaps near E_F" checked={gapOn}
            onChange={(e) => setOpts({ gap_weight: e.currentTarget.checked ? 5 : 0 })} />
        </Tooltip>
        <N label="weight" value={opts.gap_weight ?? 0} min={0} max={1000} decimals={2} step={1} w={80} disabled={!gapOn}
          onChange={(v) => setOpts({ gap_weight: v ?? 0 })} />
        <N label="window (eV)" value={opts.gap_window ?? 0.5} min={0.01} max={10} decimals={2} step={0.1} w={95} disabled={!gapOn}
          onChange={(v) => setOpts({ gap_window: v ?? 0.5 })} />
        <N label="scale (eV)" value={opts.gap_scale ?? 0.05} min={0.001} max={5} decimals={3} step={0.01} w={90} disabled={!gapOn}
          onChange={(v) => setOpts({ gap_scale: v ?? 0.05 })} />
        <N label="gaps from (eV)" value={opts.gap_min ?? 0.005} min={0} max={10} decimals={4} step={0.001} w={100} disabled={!gapOn}
          onChange={(v) => setOpts({ gap_min: v ?? 0.005 })} />
        <N label="to (eV)" value={opts.gap_max ?? 0.5} min={0} max={10} decimals={3} step={0.1} w={80} disabled={!gapOn}
          onChange={(v) => setOpts({ gap_max: v ?? 0.5 })} />
      </Group>
      <Group gap="xs" align="flex-end">
        <Tooltip multiline w={340} openDelay={400} label={"Non-orthogonal models: the overlap matrix S(k) must stay positive definite. The fit is penalised where the "
          + "smallest eigenvalue of S(k) drops below this floor; empty = SKFitter's default 0.05, 0 = no floor."}>
          <div><N label="Overlap floor (smallest eigenvalue of S)" value={opts.overlap_floor ?? null} min={0} max={0.99}
            decimals={4} step={0.01} w={230} disabled={!nonOrthogonal} onChange={(v) => setOpts({ overlap_floor: v })} /></div>
        </Tooltip>
        <Tooltip multiline w={300} openDelay={400} label="Convergence tolerance of the least-squares steps (ftol / xtol / gtol); empty = SKFitter's 1e-10.">
          <Select size="xs" w={150} label="Tolerance" clearable placeholder="1e-10 (default)"
            value={opts.tolerance == null ? null : String(opts.tolerance)}
            data={["1e-12", "1e-10", "1e-8", "1e-6"]} onChange={(v) => setOpts({ tolerance: v == null ? null : Number(v) })} />
        </Tooltip>
      </Group>
      {!nonOrthogonal && <Text size="xs" c="dimmed">The overlap floor applies to non-orthogonal models.</Text>}
    </Stack>
  );
}

/** SKFitter 1.1.3's data beyond the k-path, for the DFT files read in step 1: the off-path k-points (weight in the fit,
 *  share held out, seed of the split) and the spin texture <σ> (fitted with the spin weight, window and scale). */
export function SideDataPanel({ cfg, setCfg, opts, setOpts, dft }: {
  cfg: Cfg; setCfg: (p: Partial<Cfg>) => void; opts: FitOptions; setOpts: (p: Partial<FitOptions>) => void; dft: DftResult;
}) {
  const ek = cfg.extra_kpoints;
  const offPath = !!dft.dft.files.extra_xml;
  const spinPossible = spinTexturePossible(dft);
  if (!offPath && !spinPossible) return null;
  const setEk = (p: Partial<typeof EXTRA_KPOINTS_DEFAULTS>) => setCfg({ extra_kpoints: { ...EXTRA_KPOINTS_DEFAULTS, ...ek, ...p } });
  const spinOn = !!cfg.spin_texture;
  return (
    <Stack gap={6} data-testid="side-data-setup">
      {offPath && (
        <Group gap="xs" align="flex-end">
          <Tooltip multiline w={360} openDelay={400} label={"The off-path run of the DFT step: its fitted k-points add residuals √weight · "
            + "(E_TB − E_DFT) to the fit (0 = only reported); the held-out share is never fitted and tests the model where it was not "
            + "fitted (the report's 'held out' error, the confidence check M1). Not fitted: every point is unseen, only checked. "
            + "Fitting them does not go with a scissor or 'only DFT states of the model's orbitals'."}>
            <Checkbox size="xs" mb={6} label={`Fit the off-path k-points (${dft.extra?.kpoints ?? "?"})`} checked={!!ek}
              onChange={(e) => setCfg({ extra_kpoints: e.currentTarget.checked ? { ...EXTRA_KPOINTS_DEFAULTS } : null })} />
          </Tooltip>
        </Group>
      )}
      {offPath && ek && (
        <Group gap="xs" align="flex-end" ml="lg">
          <N label="weight" value={ek.weight} min={0} max={1000} decimals={2} step={0.5} w={80}
            onChange={(v) => setEk({ weight: v ?? 0 })} />
          <N label="held out (share)" value={ek.holdout} min={0} max={0.9} decimals={2} step={0.05} w={110}
            onChange={(v) => setEk({ holdout: v ?? 0 })} />
          <N label="seed" value={ek.seed} min={0} max={2 ** 31 - 1} w={80} onChange={(v) => setEk({ seed: v ?? 0 })} />
        </Group>
      )}
      {spinPossible && (
        <Group gap="xs" align="flex-end">
          <Tooltip multiline w={360} openDelay={400} label={"Compares the model's ⟨σx⟩, ⟨σy⟩, ⟨σz⟩ with the DFT spin texture state by state "
            + "within the window around E_F (states of degenerate pairs left out: their spin is arbitrary). The weight adds them to the fit "
            + "(0 = only reported); the scale is the size of a spin error that counts like a band error of 1 eV × scale."}>
            <Checkbox size="xs" mb={6} label="Spin texture ⟨σ⟩" checked={spinOn} disabled={!cfg.include_soc}
              onChange={(e) => { setCfg({ spin_texture: e.currentTarget.checked }); if (!e.currentTarget.checked) setOpts({ spin_weight: 0 }); }} />
          </Tooltip>
          <N label="weight" value={opts.spin_weight ?? 0} min={0} max={1000} decimals={2} step={0.5} w={80} disabled={!spinOn}
            onChange={(v) => setOpts({ spin_weight: v ?? 0 })} />
          <N label="window (eV)" value={opts.spin_window ?? 0.5} min={0.01} max={10} decimals={2} step={0.1} w={95} disabled={!spinOn}
            onChange={(v) => setOpts({ spin_window: v ?? 0.5 })} />
          <N label="scale" value={opts.spin_scale ?? 0.1} min={0.001} max={10} decimals={3} step={0.05} w={80} disabled={!spinOn}
            onChange={(v) => setOpts({ spin_scale: v ?? 0.1 })} />
        </Group>
      )}
      {spinPossible && !cfg.include_soc && <Text size="xs" c="dimmed">The spin texture is fitted with spin-orbit coupling on.</Text>}
    </Stack>
  );
}
