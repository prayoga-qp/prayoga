// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Step 3, the bands resolved by spin (C5): (a) a collinear magnet - DFT up / down and the model's states sorted by
// <σz>; (b) a spin-orbit / non-collinear model - <σx>, <σy> or <σz> of every state, the model's beside the DFT spin
// texture when it was given in the DFT step.
import { Card, Grid, Group, Stack, Text } from "@mantine/core";
import { useMemo, useState } from "react";
import { FreezablePlot } from "../classes/FreezeHere";
import { collinearSpinFigure, textureRange, textureSpinFigure } from "../../components/SkfitterPlots";
import { WrapChoice } from "../../components/WrapChoice";
import type { FitResult, SpinBands } from "../../lib/skfitter";

const SIDES = [{ value: "both", label: "Both spins" }, { value: "up", label: "Spin up" }, { value: "down", label: "Spin down" }];
const COMPONENTS = [{ value: "0", label: "⟨σx⟩" }, { value: "1", label: "⟨σy⟩" }, { value: "2", label: "⟨σz⟩" }];

/** The server view's sets for each spin choice (products/skfitter.py figure_views). */
const SIDE_SETS: Record<string, string[]> = { up: ["DFT spin up", "model, <σz> > 0"], down: ["DFT spin down", "model, <σz> < 0"] };

export function SpinBandsCard({ r }: { r: FitResult }) {
  const sb = r.spin_bands as SpinBands;
  const seed = (r as { seed?: string }).seed || "fit";
  const [side, setSide] = useState<"both" | "up" | "down">("both");
  const [comp, setComp] = useState("2");
  const figs = useMemo(() => {
    if (sb.kind === "collinear") return sb.tb_up ? [collinearSpinFigure(r, sb, side)] : [];
    const c = Number(comp) as 0 | 1 | 2;
    const label = COMPONENTS[c].label;
    const range = textureRange(sb);
    return [textureSpinFigure(r, sb.tb_e, sb.tb_s[c], `Model ${label}`, range),
      textureSpinFigure(r, sb.dft_e, sb.dft_s?.[c], sb.dft_s ? `DFT ${label}` : "DFT (no spin texture given)", range)];
  }, [r, sb, side, comp]);
  return (
    <Card withBorder p="sm" data-testid="spin-bands">
      <Stack gap="xs">
        <Group justify="space-between">
          <Text fw={600}>{sb.kind === "collinear" ? "Bands by spin" : "Spin texture of the bands"}</Text>
          {sb.kind === "collinear"
            ? <WrapChoice size="xs" aria-label="Spin" value={side} data={SIDES} onChange={(v) => setSide(v as typeof side)} />
            : <WrapChoice size="xs" aria-label="Spin component" value={comp} data={COMPONENTS} onChange={setComp} />}
        </Group>
        {sb.kind === "collinear" && sb.note && <Text size="xs" c="dimmed">{sb.note}</Text>}
        {sb.kind === "collinear" ? figs[0] && <FreezablePlot viewId={`fig:${seed}_3_spin_resolved_bands`}
            state={side === "both" ? undefined : { sets: SIDE_SETS[side] }} data={figs[0].data} layout={figs[0].layout} height={420} />
          : (
            <Grid gutter="xs">
              {figs.map((f, i) => <Grid.Col key={i} span={{ base: 12, md: 6 }}><FreezablePlot
                viewId={`fig:${seed}_${3 + i}_spin_texture_${i === 0 ? "model" : "dft"}_sz`}
                disabled={comp !== "2" ? "Freeze & attach: ⟨σz⟩ only" : undefined}
                data={f.data} layout={f.layout} height={400} /></Grid.Col>)}
            </Grid>
          )}
        <Text size="xs" c="dimmed">{sb.kind === "collinear"
          ? "Lines: the DFT bands of each spin; dashed: the model's states of the fitted window, sorted by the sign of their ⟨σz⟩."
          : "Colour: the spin component of each state (blue +1, red −1); grey: not defined (a state degenerate with its neighbour, "
            + "or in a degenerate pair in DFT). " + (sb.dft_s ? "" : "Add the bands.x spin texture in the DFT step to compare with DFT.")}</Text>
      </Stack>
    </Card>
  );
}
