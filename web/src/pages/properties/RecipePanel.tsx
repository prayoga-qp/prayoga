// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The Properties recipe of a project (prayoga-properties-recipe): open or edit one, check it against the model and the
// plan, queue it (one job per run of same-family calculations, the next one when the one before has succeeded), follow
// its runs with one status each, and download the recipe that reproduces the project's calculations. After Check, each
// calculation has a tick box: what cannot run here is left out with the reason, what has run already (same recipe, same
// model, this project) is unticked; the rest of the recipe can run later from the same file.
import { roleNote, useProjectAccess } from "../../lib/projectAccess";
import { Alert, Badge, Button, Card, Checkbox, FileButton, Group, Stack, Table, Text, Textarea } from "@mantine/core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { notifyError } from "../../components/Errors";
import { download, type ProjectDetail } from "../../lib/api";
import { fmtSeconds, recipeCheck, recipeExportPath, recipeProgress, recipeResume, recipeRun, recipeRuns, type RecipeCheck,
  type RecipeRunInfo, type RecipeStatus } from "../../lib/properties";

const STATUS_COLOR: Record<RecipeStatus, string> = { queued: "gray", running: "blue", succeeded: "green", failed: "red",
  cancelled: "gray", stopped: "orange" };

export function RecipePanel({ project, modelFile }: { project: ProjectDetail; modelFile?: string }) {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [checked, setCheckedState] = useState<RecipeCheck | null>(null);
  const [sel, setSel] = useState<number[]>([]);                  // the calculations to queue (0-based)
  const setChecked = (c: RecipeCheck | null) => {
    setCheckedState(c);
    const all = (c?.recipe?.calculations ?? []).map((_: unknown, i: number) => i);
    setSel(c ? (c.default_selection ?? (c.ok ? all : [])) : []);
  };
  const canRun = !!checked && (checked.can_run ?? checked.ok) && sel.length > 0;
  const runs = useQuery({
    queryKey: ["recipe-runs", project.id], queryFn: () => recipeRuns(project.id),
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => ["queued", "running"].includes(r.status)) ? 3000 : false),
  });
  const check = useMutation({ mutationFn: () => recipeCheck(project.id, modelFile, text), onSuccess: setChecked,
    onError: (e) => notifyError(e) });
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const run = useMutation({
    mutationFn: () => recipeRun(project.id, modelFile, text, [...sel].sort((a, b) => a - b).map((i) => i + 1)),
    onSuccess: () => {
      setChecked(null);
      qc.invalidateQueries({ queryKey: ["recipe-runs", project.id] });
      qc.invalidateQueries({ queryKey: ["project", project.id] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
    onError: (e) => notifyError(e),
  });
  const open = async (f: File | null) => {
    if (!f) return;
    setText(await f.text());
    setChecked(null);
  };
  const finished = (runs.data ?? []).some((r) => r.jobs.some((j) => j.status === "succeeded"));

  return (
    <Card withBorder mt="lg" data-testid="recipe-panel">
      <Stack gap="sm">
        <Group justify="space-between">
          <Text fw={600}>Properties recipe</Text>
          <Group gap="xs">
            <FileButton onChange={open} accept=".yaml,.yml,.json">
              {(props) => <Button size="xs" variant="default" {...props}>Open a recipe…</Button>}
            </FileButton>
            <Button size="xs" variant="default" disabled={!finished} data-testid="recipe-export"
              onClick={() => download(recipeExportPath(project.id), "properties_recipe.yaml").catch(notifyError)}>
              Download the project's recipe
            </Button>
          </Group>
        </Group>
        <Text size="xs" c="dimmed">A recipe (prayoga-properties-recipe, YAML or JSON) lists the calculations of a model in
          order, with all their inputs and engines and, optionally, checks of the results. Checking it shows what it costs and
          the jobs it becomes; queueing runs them one after the other.</Text>
        <Textarea value={text} onChange={(e) => { setText(e.currentTarget.value); setChecked(null); }} autosize minRows={4}
          maxRows={16} placeholder={"format: prayoga-properties-recipe\nversion: 1\nsource: {project: current}\ncalculations:\n  - calculator: electronic.bands"}
          styles={{ input: { fontFamily: "monospace", fontSize: 12 } }} data-testid="recipe-text" />
        <Group justify="flex-end" gap="xs">
          <Button size="xs" variant="default" onClick={() => check.mutate()} loading={check.isPending}
            disabled={!text.trim()} data-testid="recipe-check">Check</Button>
          <Button title={runNote ?? undefined} size="xs" onClick={() => run.mutate()} loading={run.isPending} disabled={!!runNote || !canRun}
            data-testid="recipe-run">Queue selected{checked?.recipe ? ` (${sel.length} of ${checked.recipe.calculations.length})` : ""}</Button>
        </Group>
        {checked && <CheckView c={checked} sel={sel} setSel={setSel} />}
        {(runs.data ?? []).length > 0 && <RunsView project={project} runs={runs.data ?? []} />}
      </Stack>
    </Card>
  );
}

function CheckView({ c, sel, setSel }: { c: RecipeCheck; sel: number[]; setSel: (s: number[]) => void }) {
  const calcs = c.recipe?.calculations ?? [];
  const done = new Set(c.done ?? []);
  const toggle = (i: number, on: boolean) => setSel(on ? [...sel.filter((k) => k !== i), i] : sel.filter((k) => k !== i));
  const left = calcs.map((_: unknown, i: number) => i).filter((i: number) => !sel.includes(i));
  return (
    <Stack gap={6} data-testid="recipe-checked">
      {c.issues.map((i, n) => (
        <Alert key={n} p="xs" color={i.level === "error" ? "red" : "yellow"}>
          <Text size="xs">{i.where ? <b>{i.where}: </b> : null}{i.message}</Text>
        </Alert>
      ))}
      {(c.warnings ?? []).map((w) => <Alert key={w} p="xs" color="yellow"><Text size="xs">{w}</Text></Alert>)}
      {calcs.length > 0 && (
        <Table fz="xs" withTableBorder>
          <Table.Thead><Table.Tr><Table.Th>Run</Table.Th><Table.Th>#</Table.Th><Table.Th>Calculation</Table.Th><Table.Th>Engine</Table.Th>
            <Table.Th>Cost</Table.Th><Table.Th>Checks</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {calcs.map((k: any, i: number) => {
              const v = c.calculations?.[i];
              return (
                <Table.Tr key={i}>
                  <Table.Td><Checkbox size="xs" checked={sel.includes(i)} disabled={!!v?.refused || !c.recipe}
                    onChange={(e) => toggle(i, e.currentTarget.checked)} aria-label={`run ${i + 1}. ${k.calculator}`}
                    data-testid={`recipe-select-${i + 1}`} /></Table.Td>
                  <Table.Td>{i + 1}</Table.Td>
                  <Table.Td>{k.calculator}{done.has(i) && <Badge ml={6} size="xs" color="green" variant="light"
                    data-testid={`recipe-done-${i + 1}`}>ran before</Badge>}</Table.Td>
                  <Table.Td>{k.engine}</Table.Td>
                  <Table.Td>{v?.refused ? <Text size="xs" c="red">{v.refused}</Text>
                    : v?.cost ? `${v.cost.kpoints.toLocaleString()} k · ${fmtSeconds(v.cost.seconds)}` : ""}</Table.Td>
                  <Table.Td>{(k.check ?? []).map((ch: any) => `${ch.kind}: ${ch.quantity}`).join("; ")}</Table.Td>
                </Table.Tr>
              );
            })}
          </Table.Tbody>
        </Table>
      )}
      {c.progress && (
        <Text size="xs" data-testid="recipe-progress">This recipe (same file, same model) has run in this project
          before: {c.progress.done.length} of {c.progress.count} calculations done{c.progress.complete ? " - complete"
          : `; still to run: ${c.progress.remaining.map((i) => i + 1).join(", ")}`}.</Text>
      )}
      {calcs.length > 0 && left.length > 0 && (c.can_run ?? c.ok) && (
        <Text size="xs" c="dimmed" data-testid="recipe-skipped">Skipped by choice (not failed; their checks count as not
          run): {left.map((i: number) => `${i + 1}. ${calcs[i].calculator}`).join(", ")}. Run them later from the same
          recipe to complete it.</Text>
      )}
      {c.ok && c.parts && (
        <Text size="xs" data-testid="recipe-parts">On <b>{c.model_name}</b>: {c.parts.length} job{c.parts.length > 1 ? "s" : ""},
          one after the other ({c.parts.map((p) => `${p.family} ${p.calculations.map((i) => i + 1).join(", ")}`).join("; ")}).</Text>
      )}
    </Stack>
  );
}

function RunsView({ project, runs }: { project: ProjectDetail; runs: RecipeRunInfo[] }) {
  const qc = useQueryClient();
  const runNote = roleNote(useProjectAccess(), "run");     // a viewer: off, with the reason
  const resume = useMutation({
    mutationFn: (id: string) => recipeResume(project.id, id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recipe-runs", project.id] });
      qc.invalidateQueries({ queryKey: ["project", project.id] });
    },
    onError: (e) => notifyError(e),
  });
  return (
    <Stack gap={4} data-testid="recipe-runs">
      <Text size="sm" fw={500}>Recipe runs</Text>
      {runs.map((r) => (
        <Card key={r.recipe_id} withBorder p="xs" data-testid={`recipe-run-${r.recipe_id}`}>
          <Group justify="space-between">
            <Group gap={6}>
              <Badge color={STATUS_COLOR[r.status]} variant="light">{r.status}</Badge>
              <Text size="sm">{r.name ?? "Recipe"}</Text>
              <Text size="xs" c="dimmed">{r.count} calculation{r.count > 1 ? "s" : ""} · parts {recipeProgress(r)}</Text>
              {r.checks.passed + r.checks.failed + (r.checks.not_run ?? 0) > 0 && (
                <Badge color={r.checks.failed ? "red" : r.checks.passed ? "green" : "gray"} variant="outline"
                  data-testid="recipe-checks">
                  checks {r.checks.passed} passed{r.checks.failed ? ` · ${r.checks.failed} failed` : ""}
                  {r.checks.not_run ? ` · ${r.checks.not_run} not run` : ""}</Badge>
              )}
              {r.recipe && (r.recipe.complete
                ? <Badge color="green" variant="light" data-testid="recipe-complete">recipe complete</Badge>
                : <Badge color="gray" variant="light" data-testid="recipe-incomplete">
                    recipe {r.recipe.done.length} of {r.recipe.count} done</Badge>)}
            </Group>
            <Group gap={4}>
            {r.resumable && (
              <Button title={runNote ?? undefined} size="compact-xs" variant="light" onClick={() => resume.mutate(r.recipe_id)} loading={resume.isPending}
                data-testid={`recipe-resume-${r.recipe_id}`} disabled={!!runNote}>Resume from part {r.resume_from}</Button>
            )}
            <Button size="compact-xs" variant="subtle" disabled={!r.jobs.some((j) => j.status === "succeeded")}
              onClick={() => download(recipeExportPath(project.id, r.recipe_id), "properties_recipe.yaml").catch(notifyError)}>
              Recipe</Button>
            </Group>
          </Group>
          {r.stopped && <Text size="xs" c="orange">{r.stopped}</Text>}
          {(r.skipped ?? []).length > 0 && (
            <Text size="xs" c="dimmed" data-testid={`recipe-skipped-${r.recipe_id}`}>
              {(r.skipped ?? []).map((s) => `${s.index + 1}. ${s.calculator}: ${s.reason}`).join("; ")}</Text>
          )}
        </Card>
      ))}
    </Stack>
  );
}
