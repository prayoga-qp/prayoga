// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The DFT module's surfaces (D-4): the slab builder - the (h k l) surface of a bulk crystal, its terminations (what is
// on top and at the bottom, alike or not, polar), the number of atomic layers, the vacuum, the in-plane supercell, the
// layers held fixed in the relaxation and the dipole correction - and, for a slab, the adsorption sites of its top
// face and the adsorbates put there (atoms or small molecules), and the references its energies need: the oriented
// bulk (surface energy), the clean slab with the adsorbate run's settings and the gas molecules (adsorption energy).
import { ActionIcon, Alert, Badge, Button, Checkbox, Group, List, Radio, Select, Stack, Table, Text, TextInput } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useDebouncedValue } from "@mantine/hooks";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorBox } from "../../components/Errors";
import { MOLECULES, surfaceAdsorbate, surfaceBuild, surfaceOptions, surfaceReference, surfaceSites, type AdsorbateIn,
  type Recipe, type SurfaceInfo } from "../../lib/qe";

const ELEMENT = /^[A-Z][a-z]?$/;
export const validSpecies = (s: string) => MOLECULES.includes(s) || ELEMENT.test(s);
const hkl = (m?: number[]) => (m ?? []).map((x) => (x < 0 ? `-${-x}` : String(x))).join(" ");

function Notes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return <Alert color="blue" p="xs"><List size="xs" spacing={2}>{notes.map((n) => <List.Item key={n}>{n}</List.Item>)}</List></Alert>;
}

/** The Surfaces tab: the slab builder for a bulk crystal, or what the slab is with its adsorbates and references. */
export function SurfacesPanel({ recipe, onChange, projectId }: { recipe: Recipe; onChange: (r: Recipe) => void; projectId?: string }) {
  const info = recipe.surface as SurfaceInfo | undefined;
  if (recipe.defect)
    return <Text size="sm" c="dimmed" data-testid="surfaces">This recipe is a defect supercell: make surfaces from the bulk crystal.</Text>;
  return (
    <Stack gap="md" data-testid="surfaces">
      {info ? <SurfaceSummary info={info} recipe={recipe} onChange={onChange} projectId={projectId} />
        : <SlabBuilder recipe={recipe} onChange={onChange} projectId={projectId} />}
    </Stack>
  );
}

// == the slab builder ====================================================================================================
function SlabBuilder({ recipe, onChange, projectId }: { recipe: Recipe; onChange: (r: Recipe) => void; projectId?: string }) {
  const [miller, setMiller] = useState<number[]>([1, 1, 1]);
  const [layers, setLayers] = useState(6);
  const [vacuum, setVacuum] = useState(20);
  const [symmetric, setSymmetric] = useState(false);
  const [term, setTerm] = useState("0");
  const [n1, setN1] = useState(1);
  const [n2, setN2] = useState(1);
  const [fix, setFix] = useState<"bottom" | "middle" | "none">("bottom");
  const [fixed, setFixed] = useState<number | null>(null);
  const [relax, setRelax] = useState(true);
  const [dipole, setDipole] = useState<string>("auto");
  const [notes, setNotes] = useState<string[]>([]);
  const [debounced] = useDebouncedValue(JSON.stringify([miller, layers, symmetric]), 500);
  const key = JSON.stringify([recipe.structure ?? null, debounced]);
  const valid = miller.some((x) => x !== 0);
  const q = useQuery({ queryKey: ["dft-surface-options", key], queryFn: () => surfaceOptions(recipe, miller, layers, symmetric),
    enabled: valid, staleTime: 300_000, retry: false, placeholderData: (p) => p });
  const o = q.data;
  const t = o?.terminations[Number(term)] ?? o?.terminations[0];
  const build = useMutation({
    mutationFn: () => surfaceBuild(recipe, {
      miller, layers, vacuum, termination: Number(term), symmetric, supercell: [[n1, 0], [0, n2]], fix,
      fixed_layers: fixed, relax: relax ? {} : null, dipole: dipole === "auto" ? null : dipole === "on" }, projectId),
    onSuccess: (r) => { setNotes(r.notes); onChange(r.recipe); },
  });
  const nLayers = t?.layers ?? layers;
  return (
    <Stack gap="sm" data-testid="slab-builder">
      <Text size="xs" c="dimmed">A surface of this crystal: a slab of atomic layers cut along the (h k l) planes of the conventional cell,
        with vacuum above and below. Its bottom layers stay at the bulk's positions while the top ones relax; when the two faces differ
        a dipole correction keeps the vacuum free of an artificial field. Then put atoms or molecules on its top face, and make the
        references for its surface energy and work function.</Text>
      <Group gap="xs" align="flex-end">
        {[0, 1, 2].map((i) => (
          <NumberField key={i} size="xs" w={64} label={"hkl"[i]} value={miller[i]} min={-4} max={4} allowDecimal={false}
            onChange={(v) => typeof v === "number" && setMiller((m) => m.map((x, k) => (k === i ? v : x)))} aria-label={`Miller ${"hkl"[i]}`} />
        ))}
        <NumberField size="xs" w={110} label="Atomic layers" value={layers} min={1} max={30} allowDecimal={false}
          onChange={(v) => typeof v === "number" && setLayers(v)} data-testid="slab-layers" />
        <NumberField size="xs" w={110} label="Vacuum (Å)" value={vacuum} min={8} max={40} step={1}
          onChange={(v) => typeof v === "number" && setVacuum(v)} />
        <Checkbox size="xs" label="the faces made alike" checked={symmetric} onChange={(e) => setSymmetric(e.currentTarget.checked)} />
        {q.isFetching && <Text size="xs" c="dimmed">finding the terminations …</Text>}
      </Group>
      {!valid && <Text size="xs" c="orange">The Miller index cannot be (0 0 0).</Text>}
      <ErrorBox error={q.error} />
      {o && (
        <>
          <Group gap={6}>
            <Badge variant="light">({hkl(o.miller)})</Badge>
            <Text size="xs">in-plane cell {o.in_plane.a_A.toFixed(3)} × {o.in_plane.b_A.toFixed(3)} Å, {o.in_plane.gamma_deg.toFixed(1)}° ·
              {" "}{o.area_A2.toFixed(2)} Å² per surface cell</Text>
          </Group>
          <Radio.Group value={term} onChange={setTerm}>
            <Table fz="xs" verticalSpacing={2} withRowBorders={false} data-testid="terminations">
              <Table.Thead><Table.Tr><Table.Th /><Table.Th>Top</Table.Th><Table.Th>Bottom</Table.Th><Table.Th>Layers</Table.Th>
                <Table.Th>Atoms</Table.Th><Table.Th>Faces</Table.Th><Table.Th /></Table.Tr></Table.Thead>
              <Table.Tbody>
                {o.terminations.map((x) => (
                  <Table.Tr key={x.index}>
                    <Table.Td><Radio size="xs" value={String(x.index)} aria-label={`termination ${x.index + 1}`} /></Table.Td>
                    <Table.Td>{x.top}</Table.Td><Table.Td>{x.bottom}</Table.Td><Table.Td>{x.layers}</Table.Td><Table.Td>{x.atoms}</Table.Td>
                    <Table.Td>{x.symmetric ? "alike" : "differ"}</Table.Td>
                    <Table.Td>
                      {!x.stoichiometric && <Badge size="xs" color="orange" variant="light">not stoichiometric</Badge>}
                      {x.polar && <Badge size="xs" color="red" variant="light">polar</Badge>}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Radio.Group>
          <Group gap="xs" align="flex-end">
            <NumberField size="xs" w={70} label="In-plane" value={n1} min={1} max={6} allowDecimal={false}
              onChange={(v) => typeof v === "number" && setN1(v)} aria-label="supercell n1" />
            <NumberField size="xs" w={70} label="×" value={n2} min={1} max={6} allowDecimal={false}
              onChange={(v) => typeof v === "number" && setN2(v)} aria-label="supercell n2" />
            <Text size="xs" c="dimmed">{(t?.atoms ?? 0) * n1 * n2} atoms</Text>
            <Checkbox size="xs" label="relax the atoms" checked={relax} onChange={(e) => setRelax(e.currentTarget.checked)} />
            <Select size="xs" w={150} label="Held fixed" disabled={!relax} value={fix} allowDeselect={false}
              data={[{ value: "bottom", label: "bottom layers" }, { value: "middle", label: "middle layers" }, { value: "none", label: "none" }]}
              onChange={(v) => v && setFix(v as "bottom" | "middle" | "none")} />
            <NumberField size="xs" w={110} label="Fixed layers" disabled={!relax || fix === "none"} value={fixed ?? Math.floor(nLayers / 2)}
              min={0} max={Math.max(0, nLayers - 1)} allowDecimal={false} onChange={(v) => typeof v === "number" && setFixed(v)} />
            <Select size="xs" w={190} label="Dipole correction" value={dipole} allowDeselect={false}
              data={[{ value: "auto", label: "when the faces differ" }, { value: "on", label: "on" }, { value: "off", label: "off" }]}
              onChange={(v) => v && setDipole(v)} />
          </Group>
          <Group gap="xs">
            <Button size="xs" onClick={() => build.mutate()} loading={build.isPending} disabled={!t} data-testid="build-slab">Make the slab</Button>
            <Text size="xs" c="dimmed">It replaces this recipe here; the bulk's settings (pseudopotentials, cutoffs, smearing, k-spacing) carry over.</Text>
          </Group>
          <ErrorBox error={build.error} />
        </>
      )}
      <Notes notes={notes} />
    </Stack>
  );
}

// == a slab: what it is, its adsorbates and its references ===============================================================
function SurfaceSummary({ info, recipe, onChange, projectId }: {
  info: SurfaceInfo; recipe: Recipe; onChange: (r: Recipe) => void; projectId?: string;
}) {
  const [notes, setNotes] = useState<string[]>([]);
  const ref = useMutation({
    mutationFn: ({ kind, species }: { kind: "bulk" | "clean" | "molecule"; species?: string }) => surfaceReference(recipe, kind, species, projectId),
    onSuccess: (r) => { setNotes(r.notes); onChange(r.recipe); },
  });
  if (info.kind === "bulk" || info.kind === "molecule")
    return (
      <Stack gap={4} data-testid="surface-summary">
        <Group gap={6}>
          <Text size="sm" fw={600}>{info.kind === "bulk" ? "Oriented bulk reference" : `${info.species} molecule`}</Text>
          {info.kind === "bulk" && <Badge size="sm" variant="light" color="gray">{info.host} {info.label}</Badge>}
        </Group>
        <Text size="xs">{info.kind === "bulk"
          ? "The bulk in the slab's in-plane cell, with the slab's in-plane k-mesh: run it once; the slab's run then shows its surface energy."
          : "In a box, at Gamma, relaxed: the gas-phase reference of an adsorption energy. Run it once with the adsorbate run's settings."}</Text>
        <Notes notes={notes} />
      </Stack>
    );
  const ads = info.adsorbates ?? [];
  return (
    <Stack gap={6} data-testid="surface-summary">
      <Group gap={6}>
        <Text size="sm" fw={600}>{info.kind === "adsorbate" ? `${info.adsorbate_label} on ` : ""}{info.host} ({hkl(info.miller)})</Text>
        <Badge size="sm" variant="light">{info.atoms_total} atoms</Badge>
        <Badge size="sm" variant="light" color="gray">{info.label}</Badge>
        <Badge size="sm" variant="light" color="gray">{info.layers} layers</Badge>
        {info.dipole && <Badge size="sm" variant="light" color="grape">dipole correction</Badge>}
        {info.reference && <Badge size="sm" variant="light" color="teal">clean reference</Badge>}
        {info.kind === "adsorbate" && <Badge size="sm" variant="light" color="cyan">{info.coverage_ML} ML</Badge>}
      </Group>
      <Text size="xs">{info.top} on top, {info.bottom} at the bottom · {info.area_A2?.toFixed(2)} Å² · {info.vacuum_A?.toFixed(1)} Å of vacuum
        {(info.fixed_layers ?? []).length > 0 && <> · layers {info.fixed_layers!.join(", ")} held fixed</>}
        {info.polar ? " · polar" : ""}{info.stoichiometric === false ? " · not stoichiometric" : ""}</Text>
      {ads.length > 0 && <Text size="xs">Adsorbates: {ads.map((a) => `${a.species} at ${a.kind} (${a.height_A} Å; atoms ${a.atoms.join(", ")})`).join("; ")}</Text>}
      {info.kind === "slab" && !info.reference && <>
        <Group gap="xs">
          <Button size="xs" variant="light" onClick={() => ref.mutate({ kind: "bulk" })} loading={ref.isPending && ref.variables?.kind === "bulk"}
            data-testid="make-bulk-ref">Make the oriented bulk reference</Button>
          <Text size="xs" c="dimmed">for the surface energy: run it once (it replaces this recipe here; the slab's recipe stays with its run)</Text>
        </Group>
        <AdsorbateBuilder recipe={recipe} onChange={(r, n) => { setNotes(n); onChange(r); }} projectId={projectId} />
      </>}
      {info.kind === "adsorbate" && <>
        <Group gap="xs">
          <Button size="xs" variant="light" onClick={() => ref.mutate({ kind: "clean" })} loading={ref.isPending && ref.variables?.kind === "clean"}
            data-testid="make-clean-ref">Make the clean slab reference</Button>
          <Text size="xs" c="dimmed">the same slab and settings without the adsorbates</Text>
        </Group>
        <Group gap="xs" data-testid="gas-refs">
          <Text size="xs">Gas-phase references:</Text>
          {[...new Set(ads.map((a) => a.species))].map((sp) => (
            <Button key={sp} size="compact-xs" variant="default" onClick={() => ref.mutate({ kind: "molecule", species: sp })}
              loading={ref.isPending && ref.variables?.species === sp} aria-label={`reference for ${sp}`}>{sp}</Button>
          ))}
          <Text size="xs" c="dimmed">a molecule in a box; an element: its reference (e.g. ½ O₂ for O)</Text>
        </Group>
      </>}
      <ErrorBox error={ref.error} />
      <Notes notes={notes} />
    </Stack>
  );
}

function AdsorbateBuilder({ recipe, onChange, projectId }: {
  recipe: Recipe; onChange: (r: Recipe, notes: string[]) => void; projectId?: string;
}) {
  const key = JSON.stringify(recipe.structure ?? null);
  const q = useQuery({ queryKey: ["dft-surface-sites", key], queryFn: () => surfaceSites(recipe), staleTime: 300_000, retry: false });
  const [species, setSpecies] = useState<Record<string, string>>({});
  const [height, setHeight] = useState<Record<string, number | null>>({});
  const [list, setList] = useState<AdsorbateIn[]>([]);
  const build = useMutation({ mutationFn: () => surfaceAdsorbate(recipe, list, {}, projectId),
    onSuccess: (r) => { setList([]); onChange(r.recipe, r.notes); } });
  const sites = q.data?.sites ?? [];
  return (
    <Stack gap={4} data-testid="adsorbate-builder">
      <Text size="sm" fw={600} mt="xs">Adsorbates on the top face</Text>
      <ErrorBox error={q.error} />
      {sites.length > 0 && (
        <Table fz="xs" verticalSpacing={2} withRowBorders={false} data-testid="adsorption-sites">
          <Table.Thead><Table.Tr><Table.Th>Site</Table.Th><Table.Th>Surface atoms</Table.Th><Table.Th>Height (Å)</Table.Th><Table.Th>Add</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {sites.map((s) => {
              const sp = (species[s.id] ?? "").trim();
              return (
                <Table.Tr key={s.id}>
                  <Table.Td>{s.kind}<Text span size="xs" c="dimmed"> ({s.id}{s.below_layer ? `; atom below in layer ${s.below_layer} from the top` : ""})</Text></Table.Td>
                  <Table.Td>{s.coordination} {s.surface_element} at {s.nearest_A.toFixed(2)} Å in the plane</Table.Td>
                  <Table.Td>
                    <NumberField size="xs" w={80} placeholder="auto" value={height[s.id] ?? ""} min={0.5} max={5} step={0.1} decimalScale={2}
                      onChange={(v) => setHeight((m) => ({ ...m, [s.id]: typeof v === "number" ? v : null }))} aria-label={`height at ${s.id}`} />
                  </Table.Td>
                  <Table.Td>
                    <Group gap={4} wrap="nowrap">
                      <TextInput size="xs" w={64} placeholder="O, CO" value={species[s.id] ?? ""} aria-label={`adsorbate at ${s.id}`}
                        onChange={(e) => setSpecies((m) => ({ ...m, [s.id]: e.currentTarget.value }))} />
                      <Button size="compact-xs" variant="default" disabled={!validSpecies(sp)}
                        onClick={() => setList((l) => [...l, { species: sp, site: s.id, ...(height[s.id] != null ? { height: height[s.id]! } : {}) }])}>Add</Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              );
            })}
          </Table.Tbody>
        </Table>
      )}
      <Text size="xs" c="dimmed">An element or a molecule ({MOLECULES.join(", ")}; the binding atom first, down). The height is above the top
        layer; auto: the covalent radii. The adsorbates and the free layers relax.</Text>
      {list.length > 0 && <Group gap={6} data-testid="adsorbate-list">
        {list.map((a, i) => (
          <Badge key={i} variant="light" size="lg" rightSection={<ActionIcon size="xs" variant="transparent" aria-label={`remove ${a.species}`}
            onClick={() => setList((l) => l.filter((_, k) => k !== i))}>×</ActionIcon>}>{a.species}@{a.site}</Badge>
        ))}
        <Button size="xs" onClick={() => build.mutate()} loading={build.isPending} data-testid="build-adsorbate">Put them on the slab</Button>
      </Group>}
      <ErrorBox error={build.error} />
    </Stack>
  );
}
