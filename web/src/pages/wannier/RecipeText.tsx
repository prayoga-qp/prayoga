// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Route A's recipe as text (prayoga-wannier-recipe, YAML or JSON): a recipe file opened on the Source step sets the
// steps from it, and the Run step shows the final recipe, editable - the text is what is checked and submitted. The
// steps follow the text where they can show it; a later change in the steps rebuilds the text from them.
import { Alert, Badge, Button, FileButton, Group, Loader, Stack, Text, Textarea } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import { useEffect, useRef, useState } from "react";
import { notifyError } from "../../components/Errors";
import { buildRecipe, editedRecipe, memoryFromRecipe, stableKey, wannierParse, type WannierCheck,
  type WannierMemory } from "../../lib/wannier";
import type { Remember } from "./WannierWorkspace";

/** The memory after reading a recipe: the steps set from it, and the text kept as the recipe that runs. */
export function applyRecipe(mem: WannierMemory, text: string, recipe: Record<string, unknown>, notes: string[] = []): Partial<WannierMemory> {
  const patch = memoryFromRecipe(recipe, mem);
  const next = { ...mem, ...patch };
  return { ...patch, source: "dft", edited: { text, recipe, from: stableKey(buildRecipe(next)), notes } };
}

const readText = (f: File): Promise<string> =>
  typeof f.text === "function" ? f.text() : new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result ?? ""));
    r.onerror = () => fail(r.error);
    r.readAsText(f);
  });

/** "Open a recipe file…": a .yaml / .json Wannier recipe sets the steps, and its text becomes the recipe that runs. */
export function RecipeFileButton({ mem, remember, onLoaded, label = "Open a recipe file…" }: {
  mem: WannierMemory; remember: Remember; onLoaded?: (next: WannierMemory) => void; label?: string;
}) {
  const [busy, setBusy] = useState(false);
  const open = async (f: File | null) => {
    if (!f) return;
    setBusy(true);
    try {
      const text = await readText(f);
      const r = await wannierParse(text, mem.dft_run, /\.json$/i.test(f.name) ? "json" : "yaml");
      const patch = applyRecipe(mem, r.notes.length ? r.yaml : text, r.recipe, r.notes);
      remember(patch);
      onLoaded?.({ ...mem, ...patch });
    } catch (e) {
      notifyError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <FileButton onChange={open} accept=".yaml,.yml,.json">
      {(props) => <Button size="xs" variant="default" loading={busy} data-testid="wannier-recipe-file" {...props}>{label}</Button>}
    </FileButton>
  );
}

/** The final recipe (Run step): the steps' recipe as YAML until the user edits it; the edited text is parsed by the
 * server, sets the steps where it can, and is what the check and the run use. `onBlocked`: an edit not yet read, or
 * one that does not parse. */
export function RecipeText({ mem, remember, check, onBlocked }: {
  mem: WannierMemory; remember: Remember; check?: WannierCheck; onBlocked: (b: boolean) => void;
}) {
  const edited = editedRecipe(mem);
  const stale = !!mem.edited && !edited;                 // the steps changed after the text was edited
  const follow = edited?.text ?? check?.yaml ?? "";
  const [text, setText] = useState(follow);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef({ mem, text });
  latest.current = { mem, text };
  useEffect(() => { if (!dirty) setText(follow); }, [follow]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => onBlocked(dirty || !!error), [dirty, error]); // eslint-disable-line react-hooks/exhaustive-deps
  const [draft] = useDebouncedValue(text, 700);
  useEffect(() => {
    if (!dirty || !draft.trim() || draft !== latest.current.text) return;   // the text settled, and edited
    let live = true;
    wannierParse(draft, latest.current.mem.dft_run).then((r) => {
      if (!live || latest.current.text !== draft) return;   // typed on meanwhile: the next pause reads it
      setError("");
      remember(applyRecipe(latest.current.mem, draft, r.recipe, r.notes));
      setDirty(false);
    }).catch((e) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [draft, dirty]); // eslint-disable-line react-hooks/exhaustive-deps

  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/yaml" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${(mem.seed || "wannier").replace(/[^A-Za-z0-9_.-]+/g, "_")}_wannier_recipe.yaml`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };
  const reset = () => { setDirty(false); setError(""); remember({ edited: null }); };
  return (
    <Stack gap={4} data-testid="wannier-recipe-text">
      <Group justify="space-between">
        <Group gap="xs">
          <Text size="sm" fw={600}>The recipe that runs</Text>
          {(edited || dirty) && <Badge size="xs" color="grape" variant="light">edited</Badge>}
          {dirty && !error && <Loader size="xs" />}
        </Group>
        <Group gap="xs">
          <RecipeFileButton mem={mem} remember={(p) => { setDirty(false); setError(""); remember(p); }} label="Open a file…" />
          <Button size="xs" variant="default" onClick={download} disabled={!text}>Download</Button>
          {(edited || dirty || error) && <Button size="xs" variant="subtle" onClick={reset} data-testid="recipe-text-reset">Rebuild from the steps</Button>}
        </Group>
      </Group>
      {stale && <Alert color="gray" p="xs" withCloseButton onClose={() => remember({ edited: null })}><Text size="xs">You changed the steps after editing the text: the text is rebuilt from the steps
        (your earlier edits are not used).</Text></Alert>}
      {edited?.notes?.map((n) => <Text key={n} size="xs" c="orange.8">{n}</Text>)}
      {!text && !dirty ? <Loader size="xs" /> : (
        <Textarea value={text} autosize minRows={10} maxRows={26} spellCheck={false} aria-label="Wannier recipe (YAML)"
          styles={{ input: { fontFamily: "var(--mantine-font-family-monospace)", fontSize: 12 } }}
          onChange={(e) => { setDirty(true); setText(e.currentTarget.value); }} />
      )}
      {error && <Text size="xs" c="red" data-testid="recipe-text-error">{error}</Text>}
      <Text size="xs" c="dimmed">Edit anything here (YAML or JSON, prayoga-wannier-recipe version 1); the steps and the checks follow, and
        this text is what is submitted. Changing a step afterwards rebuilds it from the steps.</Text>
    </Stack>
  );
}
