// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Step 4, "Export & properties": the Wannier90 export of the fit with its band check (the written model vs the fit and DFT,
// the desktop's ResultsPage "bands"), and the way to Properties, where the fit's properties are computed (Berry
// curvature, spin Berry curvature, AHC, SHC, Wilson loops, Chern numbers moved there in M3f; an illustrative project
// continues there with its own calculations). Property runs made here before M3f stay viewable below.
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Anchor, Badge, Button, Card, Checkbox, Code, Group, Image, Loader, SimpleGrid, Stack, Table, Tabs, Text } from "@mantine/core";
import { NumberField } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { ErrorBox, notifyError } from "../../components/Errors";
import { CancelButton, JobProgress } from "../../components/Jobs";
import { RefLinks } from "../../components/RefLinks";
import { limitError, PreviousRuns } from "../../components/RunCard";
import { download, fileBlob, post, type Job, type ProjectDetail } from "../../lib/api";
import { useLiveJob, useMe } from "../../lib/hooks";
import { continueInProperties } from "../../lib/properties";
import { tagged, useReferences } from "../../lib/references";
import { exportKmesh, exportMeshText, type DftResult, type ExportResult, type FitResult, type PropItem, type PropResult, type SkForms,
  type SkMemory } from "../../lib/skfitter";

export function PropertiesStep({ project, dft, fitJob, mem, remember, onBack }: {
  project: ProjectDetail; forms: SkForms; dft: DftResult; fitJob: Job; mem: SkMemory; update?: (m: Partial<SkMemory>) => void;
  remember: (m: Partial<SkMemory>) => void; onBack: () => void;
}) {
  const qc = useQueryClient();
  const { data: me } = useMe();
  const { data: refSections } = useReferences();            // "[n]" beside each method (skfitter/skfitter_references)
  const refs = (tag: string) => tagged(refSections, "skfitter", `skfitter-${tag}`);
  const fit = fitJob.result as FitResult;
  const lattice = dft.meta.lattice;
  const limits = project.limits ?? me?.limits;
  const exportAllowed = !!limits?.["properties.geometric.enabled"];    // an example may run with Advanced
  const propsAllowed = !!limits?.["properties.enabled"];
  const nav = useNavigate();
  const toProps = useMutation({
    mutationFn: () => continueInProperties(fitJob.id),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["projects"] }); qc.invalidateQueries({ queryKey: ["me"] }); nav(`/projects/${p.id}`); },
    onError: (e) => notifyError(e),
  });

  // -- Wannier export (belongs to the fit it was made from) ------------------------------------------------------
  const [kmesh, setKmesh] = useState<number[]>(() => mem.export_kmesh ?? exportKmesh(lattice));
  const [auto, setAuto] = useState(true);               // non-orthogonal models: raise the mesh until the bands agree
  const [tol, setTol] = useState(1.0);
  const { job: exportJob } = useLiveJob(mem.export?.fit_job === fitJob.id ? mem.export.job : undefined);
  const exported = exportJob?.status === "succeeded" ? (exportJob.result as ExportResult) : undefined;
  const ref = { dft: dft.dft, elements: dft.meta.elements, cfg: fit.cfg, seed: fit.seed,
    param_file: fit.param_file ?? fit.files?.[`${fit.seed}_fit.json`] };
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const doExport = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: "skfitter.export", project_id: project.id,
      params: { ...ref, kmesh: fit.non_orthogonal && !auto ? kmesh : "auto", tolerance_meV: tol } }),
    onSuccess: (j) => { remember({ export: { job: j.id, fit_job: fitJob.id } }); qc.invalidateQueries({ queryKey: ["project", project.id] }); },
  });
  const exportBusy = exportJob && (exportJob.status === "queued" || exportJob.status === "running");

  // -- band checks and property runs made here before C4 / M3f (viewable; the export now checks its own bands) ----
  const { job: propsJob } = useLiveJob(mem.props_job);
  const propsBusy = propsJob && (propsJob.status === "queued" || propsJob.status === "running");
  const results = propsJob?.result as PropResult | undefined;
  const proceed = mem.props_continue;                    // an illustrative project continues in Properties

  return (
    <Stack mt="md" gap="md">
      <Card withBorder data-testid="properties-link">
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <div>
            <Text fw={600}>Properties of this fit</Text>
            {proceed ? (
              <Text size="sm">This illustrative project continues in Properties: <b>{proceed}</b>. The calculations are set up there
                for your fit.</Text>
            ) : (
              <Text size="sm">Bands with weights, DOS, effective masses, Berry curvature, Wilson loops, Chern numbers and the anomalous
                and spin Hall conductivities of this fit are computed in Properties - for any model (fits, Wannier90, uploads), with
                fields and gap changes.</Text>
            )}
            {!propsAllowed && <Text size="xs" c="orange" mt={4}>Properties is not part of your plan.</Text>}
          </div>
          <Button variant="filled" onClick={() => toProps.mutate()} loading={toProps.isPending} disabled={!propsAllowed}
            data-testid="continue-in-properties" style={{ flexShrink: 0 }}>
            {proceed ? "Continue in Properties →" : "Properties of this model →"}
          </Button>
        </Group>
      </Card>

      <Card withBorder>
        <Text fw={600}>Wannier90 export with band check (optional)<RefLinks refs={refs("wannier")} /></Text>
        {!exportAllowed ? (
          <ErrorBox error={limitError({ detail: "The Wannier export is not included in your plan.",
            limit: "properties.geometric.enabled", allowed: 0, requested: 1 })} />
        ) : (
          <>
            <Text size="sm" c="dimmed">
              Writes {fit.seed}_hr.dat, {fit.seed}_tb.dat and {fit.seed}_centres.xyz from the fitted Hamiltonian (for Wannier90-based
              codes and WannierBerri), then checks the written model: its bands against the fit's own on the path and at random
              k-points, and both against the DFT bands. {fit.non_orthogonal
                ? "This model is non-orthogonal: H(R) is its Löwdin-orthogonalised Hamiltonian sampled on a k-mesh - automatic raises the mesh until the bands within 1 eV of E_F agree to the tolerance."
                : "This model is orthogonal: H(R) is exact, no k-mesh needed."}
            </Text>
            <Group mt="xs" align="flex-end" gap="xs">
              {fit.non_orthogonal && (
                <>
                  <Checkbox size="xs" mb={6} label="automatic k-mesh" checked={auto} onChange={(e) => setAuto(e.currentTarget.checked)} />
                  {!auto && <Kmesh label="Export k-mesh" value={kmesh} onChange={setKmesh} />}
                </>
              )}
              <NumberField size="xs" w={140} label="band check tolerance (meV)" value={tol} min={0.01} max={50} step={0.5}
                decimalScale={2} onChange={(v) => setTol(typeof v === "number" ? v : 1)} />
              <Button title={runNote ?? undefined} size="xs" onClick={() => doExport.mutate()} loading={doExport.isPending} disabled={!!runNote || !!exportBusy}
                data-testid="export-button">{exported ? "Export again" : "Export and check"}</Button>
            </Group>
            <ErrorBox error={doExport.error} />
            {exportBusy && <JobProgress job={exportJob!} />}
            {exportJob?.error && <ErrorBox error={new Error(exportJob.error)} />}
            {exported ? <ExportView r={exported} /> : <Text size="sm" mt={4} c="dimmed">Not exported yet.</Text>}
          </>
        )}
      </Card>

      <Group justify="space-between">
        <Button variant="default" onClick={onBack}>← Back to the fit</Button>
      </Group>

      {propsJob && (
        <Card withBorder>
          <Group justify="space-between" mb="xs">
            <Text fw={600}>Results</Text>
            <CancelButton job={propsJob} label="Stop after the current step" />
          </Group>
          <JobProgress job={propsJob} />
          {propsJob.error && <ErrorBox error={new Error(propsJob.error)} />}
          {results?.stopped && <Alert color="yellow" p="xs" mb="xs"><Text size="sm">{results.stopped} The finished results are kept.</Text></Alert>}
          {results?.unit_hint && <Text size="sm" c="dimmed">{results.unit_hint}</Text>}
          {results?.items?.length ? <ResultTabs items={results.items} /> : propsBusy ? <Text size="sm" c="dimmed">The results appear here as each one finishes.</Text> : null}
        </Card>
      )}
      <PreviousRuns project={project} kind="skfitter.properties" current={mem.props_job} onOpen={(id) => remember({ props_job: id })}
        describe={describeStep4} />
    </Stack>
  );
}

/** A run of step 4 in the list: the band check, or (made before M3f) a set of properties. */
export function describeStep4(p: Record<string, any>): string {
  const specs = (p.specs ?? []) as { kind: string }[];
  if (specs.length && specs.every((s) => s.kind === "bands")) return `${p.seed ?? ""} · band check`;
  return `${p.seed ?? ""} · ${specs.length} propert${specs.length === 1 ? "y" : "ies"} (before Properties)`;
}

function Kmesh({ label, value, onChange }: { label: string; value: number[]; onChange: (v: number[]) => void }) {
  return (
    <div>
      <Text size="xs" fw={500} mb={2}>{label}</Text>
      <Group gap={4} wrap="nowrap">
        {[0, 1, 2].map((i) => (
          <NumberField key={i} size="xs" w={70} min={1} max={400} value={value[i]} aria-label={`${label} ${"abc"[i]}`} allowDecimal={false}
            onChange={(v) => typeof v === "number" && onChange(value.map((x, j) => (j === i ? v : x)))} />
        ))}
      </Group>
    </div>
  );
}

export function ResultTabs({ items }: { items: PropItem[] }) {
  const [tab, setTab] = useState<string | null>(items[items.length - 1]?.tag ?? null);
  useEffect(() => { setTab(items[items.length - 1]?.tag ?? null); }, [items.length]);   // show the newest result
  return (
    <Tabs value={tab} onChange={setTab} mt="xs">
      <Tabs.List>
        {items.map((it) => (
          <Tabs.Tab key={it.tag} value={it.tag} color={it.error ? "red" : undefined} title={it.label}>
            {it.label.length > 48 ? it.label.slice(0, 48) + "…" : it.label}
          </Tabs.Tab>
        ))}
      </Tabs.List>
      {items.map((it) => <Tabs.Panel key={it.tag} value={it.tag} pt="sm"><ResultTab item={it} /></Tabs.Panel>)}
    </Tabs>
  );
}

/** 2 -> "2nd", 3 -> "3rd", 11 -> "11th", ... */
export function ordinal(n: number): string {
  const t = n % 100, u = n % 10;
  return `${n}${t >= 11 && t <= 13 ? "th" : u === 1 ? "st" : u === 2 ? "nd" : u === 3 ? "rd" : "th"}`;
}

function StoredImage({ fileId, alt }: { fileId: string; alt: string }) {
  const q = useQuery({ queryKey: ["file-blob", fileId], queryFn: () => fileBlob(`/files/${fileId}/download`), staleTime: Infinity });
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    if (!q.data) return;
    const u = URL.createObjectURL(q.data);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [q.data]);
  if (q.error) return <ErrorBox error={q.error} />;
  return url ? <Image src={url} alt={alt} fit="contain" /> : <Loader size="sm" />;
}

/** A failed property: the error, and its Python traceback behind a toggle (closed at first). */
export function FailedResult({ item }: { item: PropItem }) {
  const [open, setOpen] = useState(false);
  return (
    <Stack gap={4}>
      <Text fw={600}>{item.label}</Text>
      <Text size="sm" c="red">This calculation failed: {item.error}</Text>
      {item.traceback ? (
        <>
          <Anchor component="button" type="button" size="xs" ta="left" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? "▾ Hide the full traceback" : "▸ Show the full traceback"}
          </Anchor>
          {open && <Code block style={{ maxHeight: 360, overflow: "auto", fontSize: 11 }}>{item.traceback}</Code>}
        </>
      ) : (
        <Text size="xs" c="dimmed">The full traceback is in the run's log (Jobs page, once the run has finished).</Text>
      )}
    </Stack>
  );
}

export function ResultTab({ item }: { item: PropItem }) {
  if (item.error) return <FailedResult item={item} />;
  const tb = item.table;
  const name = (ext: string) => `${item.tag}.${ext}`;
  return (
    <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
      <div>{item.png ? <StoredImage fileId={item.png} alt={item.label} /> : <Text c="dimmed">No plot.</Text>}</div>
      <Stack gap="xs">
        <Text fw={600}>{item.label}</Text>
        {!!item.summary?.length && (
          <Table withRowBorders={false} verticalSpacing={2}>
            <Table.Tbody>
              {item.summary.map(([k, v]) => (
                <Table.Tr key={k}><Table.Td><Text size="xs" c="dimmed">{k}</Text></Table.Td><Table.Td><Text size="sm">{v}</Text></Table.Td></Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
        {item.notes?.map((n) => <Text key={n} size="xs" c="dimmed">• {n}</Text>)}
        {tb && tb.rows.length > 0 && (
          <>
            <Text size="sm" fw={600}>Data ({tb.n_total} rows{tb.step && tb.step > 1 ? `, every ${ordinal(tb.step)} shown` : ""})</Text>
            <Table.ScrollContainer minWidth={300} mah={300}>
              <Table stickyHeader striped verticalSpacing={1} fz="xs">
                <Table.Thead><Table.Tr>{tb.headers.map((h) => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
                <Table.Tbody>{tb.rows.map((r, i) => <Table.Tr key={i}>{r.map((c, j) => <Table.Td key={j}>{c}</Table.Td>)}</Table.Tr>)}</Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </>
        )}
        <Group gap="xs">
          {item.png && <Button size="xs" variant="light" onClick={() => download(`/files/${item.png}/download`, name("png")).catch(notifyError)}>Plot (.png)</Button>}
          {item.dat && <Button size="xs" variant="light" onClick={() => download(`/files/${item.dat}/download`, name("dat")).catch(notifyError)}>Data (.dat)</Button>}
          {item.elapsed != null && <Text size="xs" c="dimmed">{item.elapsed.toFixed(1)} s</Text>}
        </Group>
      </Stack>
    </SimpleGrid>
  );
}

const SET_NAMES: Record<string, string> = { path: "on the fitted k-path", random: "at random k-points" };

/** The export's files and its band check (C4): the written model against SKFitter's bands and the DFT bands. */
export function ExportView({ r }: { r: ExportResult }) {
  const c = r.check;
  const [png, setPng] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    // files.* are file ids (as get() below uses them), not paths
    if (r.files.png) fileBlob(`/files/${r.files.png}/download`).then((b) => { url = URL.createObjectURL(b); setPng(url); })
      .catch(() => setPng(null));
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [r.files.png]);
  const get = (role: keyof ExportResult["files"]) => r.files[role] && r.names[role]
    ? download(`/files/${r.files[role]}/download`, r.names[role]!).catch(notifyError) : undefined;
  return (
    <Stack gap={6} mt="xs" data-testid="export-view">
      <Group gap="xs">
        {r.files.zip && <Button size="xs" variant="light" onClick={() => get("zip")}>Download all (.zip)</Button>}
        <Text size="xs" c="dimmed">or {(["hr", "tb", "centres", "check", "png"] as const).filter((x) => r.files[x]).map((x, i) => (
          <Anchor key={x} component="button" size="xs" ml={i ? 6 : 0} onClick={() => get(x)}>{r.names[x]}</Anchor>))}</Text>
      </Group>
      <Text size="xs">{exportMeshText(r)}{c ? ` · ${c.num_wann} Wannier functions, ${c.n_R} R blocks` : ""}</Text>
      {r.mesh_note && <Text size="xs" c="dimmed" data-testid="mesh-note">{r.mesh_note}</Text>}
      {c ? (
        <>
          <Group gap="xs">
            <Badge color={c.passed ? "green" : "red"} variant="filled" data-testid="band-check-verdict">{c.passed ? "band check passed" : "band check failed"}</Badge>
            <Text size="xs">largest RMS within 1 eV of E_F {c.worst_rms_near_fermi_meV.toPrecision(3)} meV (tolerance {c.tolerance_meV} meV)</Text>
          </Group>
          {!c.passed && <Text size="xs" c="red">The written model does not reproduce the fit's bands: {r.exact ? "unexpected for an exact export - please report it."
            : "export again with a finer k-mesh (or the automatic mesh)."}</Text>}
          <Table fz="xs" verticalSpacing={2} data-testid="band-check-table">
            <Table.Thead><Table.Tr><Table.Th>written model − fit</Table.Th><Table.Th>k-points</Table.Th>
              <Table.Th>RMS / max within 1 eV of E_F</Table.Th><Table.Th>RMS / max, all bands</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {Object.entries(c.sets).map(([k, v]) => (
                <Table.Tr key={k}><Table.Td>{SET_NAMES[k] ?? k}</Table.Td><Table.Td>{v.n_k}</Table.Td>
                  <Table.Td>{v.rms_near_fermi_meV.toPrecision(3)} / {v.max_near_fermi_meV.toPrecision(3)} meV</Table.Td>
                  <Table.Td>{v.rms_meV.toPrecision(3)} / {v.max_meV.toPrecision(3)} meV</Table.Td></Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          <Text size="xs">Against DFT on the path: fit {c.vs_dft_path.skfitter_rmse_meV.toFixed(2)} meV, written model{" "}
            {c.vs_dft_path.written_rmse_meV.toFixed(2)} meV (RMSE).</Text>
          {png && <Image src={png} alt="DFT, fit and written Wannier90 bands" maw={720} data-testid="band-check-plot" />}
        </>
      ) : <Text size="xs" c="dimmed">Exported before the band check was part of the export: export again to check it.</Text>}
    </Stack>
  );
}
