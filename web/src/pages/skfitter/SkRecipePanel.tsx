// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The SKFitter recipe on the set-up step (prayoga-skfitter-recipe, or a skfitter.toml): open or paste one, check it
// against this project's DFT run and the plan, then fill the set-up form with it or run it as it is (the fit job makes
// the starting values and evaluates the recipe's checks; the result step shows them).
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Badge, Button, Card, FileButton, Group, Stack, Table, Text, Textarea } from "@mantine/core";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { notifyError } from "../../components/Errors";
import { post, type Job } from "../../lib/api";
import { looksLikeToml, skRecipeCheck, type DftResult, type SkRecipeCheck } from "../../lib/skfitter";

export function SkRecipePanel({ projectId, dftJobId, dft, seed, onFill, onStarted }: {
  projectId: string; dftJobId: string; dft: DftResult; seed: string;
  onFill: (setup: NonNullable<SkRecipeCheck["setup"]>) => void; onStarted: (jobId: string, setup: NonNullable<SkRecipeCheck["setup"]>) => void;
}) {
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState<string | undefined>();
  const [checked, setChecked] = useState<SkRecipeCheck | null>(null);
  const toml = looksLikeToml(text, fileName);
  const check = useMutation({ mutationFn: () => skRecipeCheck(dftJobId, text, toml), onSuccess: setChecked,
    onError: (e) => notifyError(e) });
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const run = useMutation({
    mutationFn: () => post<Job>("/jobs", { kind: "skfitter.fit", project_id: projectId, params: {
      dft: dft.dft, elements: dft.meta.elements, cfg: {}, recipe: checked?.recipe, seed: checked?.setup?.seed ?? seed } }),
    onSuccess: (j) => { if (checked?.setup) onStarted(j.id, checked.setup); setChecked(null); },
    onError: (e) => notifyError(e),
  });
  const open = async (f: File | null) => {
    if (!f) return;
    setText(await f.text());
    setFileName(f.name);
    setChecked(null);
  };
  const edit = (t: string) => { setText(t); setFileName(undefined); setChecked(null); };
  return (
    <Card withBorder data-testid="sk-recipe-panel">
      <Stack gap="xs">
        <Group justify="space-between">
          <Text fw={600}>SKFitter recipe</Text>
          <FileButton onChange={open} accept=".yaml,.yml,.json,.toml">
            {(props) => <Button size="xs" variant="default" {...props}>Open a recipe or skfitter.toml…</Button>}
          </FileButton>
        </Group>
        <Text size="xs" c="dimmed">A recipe (prayoga-skfitter-recipe, YAML or JSON) holds a whole fit: the model and fit set-up
          with skfitter.toml's names, where the fit starts and checks of its result. A skfitter.toml works too ([dft] is not
          used: the recipe runs on this project's DFT run). Check it first; then fill the form with it, or run it as it is.</Text>
        <Textarea value={text} onChange={(e) => edit(e.currentTarget.value)} autosize minRows={3} maxRows={14}
          placeholder={"format: prayoga-skfitter-recipe\nversion: 1\nsource: {project: true}\nmodel:\n  orbitals: {C: [pz]}"}
          styles={{ input: { fontFamily: "monospace", fontSize: 12 } }} data-testid="sk-recipe-text" />
        <Group justify="flex-end" gap="xs">
          {toml && <Badge variant="light" color="gray" data-testid="sk-recipe-toml">skfitter.toml</Badge>}
          <Button size="xs" variant="default" onClick={() => check.mutate()} loading={check.isPending} disabled={!text.trim()}
            data-testid="sk-recipe-check">Check</Button>
          <Button size="xs" variant="default" disabled={!checked?.ok || !checked.setup}
            onClick={() => checked?.setup && onFill(checked.setup)} data-testid="sk-recipe-fill">Fill the set-up form</Button>
          <Button title={runNote ?? undefined} size="xs" disabled={!!runNote || !checked?.ok} loading={run.isPending} onClick={() => run.mutate()}
            data-testid="sk-recipe-run">Run the recipe</Button>
        </Group>
        {checked && <CheckView c={checked} />}
      </Stack>
    </Card>
  );
}

function CheckView({ c }: { c: SkRecipeCheck }) {
  const s = c.setup;
  const r = c.recipe;
  return (
    <Stack gap={6} data-testid="sk-recipe-checked">
      {c.issues.map((i, n) => (
        <Alert key={n} p="xs" color={i.level === "error" ? "red" : i.level === "warning" ? "yellow" : "blue"}>
          <Text size="xs">{i.where ? <b>{i.where}: </b> : null}{i.message}</Text>
        </Alert>
      ))}
      {c.notes.map((n) => <Text key={n} size="xs" c="dimmed">{n}</Text>)}
      {c.ok && s && r && (
        <Text size="xs" data-testid="sk-recipe-summary">
          <b>{r.name}</b>: {Object.entries(s.cfg.orbital_config).map(([e, o]) => `${e} ${o.join(" ")}`).join(", ")} ·
          {" "}{s.cfg.n_bands_below} below / {s.cfg.n_bands_above} above E_F · {s.cfg.n_neighbors} shells
          {s.cfg.include_soc ? " · spin-orbit" : ""}{s.cfg.non_orthogonal ? " · overlaps" : ""} ·
          {" "}{s.opts.method === "de" ? "differential evolution" : `least squares × ${s.opts.n_starts}`} · start:
          {" "}{s.start.parameters ? "a previous fit" : s.start.set ?? "harrison"}
          {Object.keys(s.start.fix ?? {}).length ? `, ${Object.keys(s.start.fix ?? {}).length} fixed` : ""}
        </Text>
      )}
      {c.ok && r && r.checks.length > 0 && (
        <Table fz="xs" withTableBorder data-testid="sk-recipe-checks">
          <Table.Thead><Table.Tr><Table.Th>Check</Table.Th><Table.Th>Expected</Table.Th><Table.Th>Kind</Table.Th>
            <Table.Th>Source</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {r.checks.map((ch, n) => (
              <Table.Tr key={n}>
                <Table.Td>{ch.quantity}</Table.Td>
                <Table.Td>{ch.max != null ? `at most ${ch.max}` : `${ch.value} ± ${ch.abs ?? `${(ch.rel ?? 0) * 100} %`}`}</Table.Td>
                <Table.Td>{ch.kind}</Table.Td>
                <Table.Td>{ch.source ?? ""}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </Stack>
  );
}

/** The checks of a fit made from a recipe, passed / failed (the result step). */
export function RecipeChecksCard({ recipe }: { recipe: { name: string; checks: { quantity: string; kind: string; passed: boolean;
  message: string; source?: string }[]; notes?: string[] } }) {
  const failed = recipe.checks.filter((c) => !c.passed).length;
  return (
    <Card withBorder p="xs" mt="xs" data-testid="sk-recipe-result">
      <Group gap={6} mb={4}>
        <Text size="sm" fw={600}>Recipe: {recipe.name}</Text>
        {recipe.checks.length > 0 && <Badge color={failed ? "red" : "green"} variant="light">
          checks {recipe.checks.length - failed} passed{failed ? ` · ${failed} failed` : ""}</Badge>}
      </Group>
      {recipe.checks.map((c, n) => (
        <Text key={n} size="xs" c={c.passed ? undefined : "red"} data-passed={c.passed}>
          {c.passed ? "PASS" : "FAIL"} [{c.kind}] {c.message}{c.source ? ` - ${c.source}` : ""}</Text>
      ))}
      {(recipe.notes ?? []).map((n) => <Text key={n} size="xs" c="dimmed">{n}</Text>)}
    </Card>
  );
}
