// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Freeze & Attach from where the student looks (classes, the A7 stack-test findings): in a student's own assignment
// copy, while the assignment is open and has questions, every plot gets "Freeze & attach ▾" and every result value and
// table cell a small freeze icon, each with the assignment's questions. The browser sends only the run, which plot or
// value, and the view (axis ranges, the series shown); the server draws the figure from the stored result and keeps PNG
// + SVG with the fingerprint and provenance - it never takes an image from the browser. After freezing: a toast
// "Attached to Question n" with Undo.
import { ActionIcon, Button, Group, Menu, Stack, Text, Tooltip } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useRef, type ReactNode } from "react";
import { Plot } from "../../components/Plot";
import { notifyError } from "../../components/Errors";
import { del, post, type FrozenAttachment, type Question } from "../../lib/api";

export interface FreezeTarget {
  assignmentId: string;
  questions: Question[];
  jobId?: string;             // the run shown (a finished run of the copy)
  prefix?: string;            // where its result sits in the stored result ("results[0]" for a Properties result)
}

export const FreezeContext = createContext<FreezeTarget | null>(null);

/** The freeze target here, when the page shows a finished run of the student's own open assignment copy. */
export function useFreezeHere(): (FreezeTarget & { jobId: string }) | null {
  const t = useContext(FreezeContext);
  return t && t.jobId && t.questions.length ? (t as FreezeTarget & { jobId: string }) : null;
}

/** Inside a Freeze context: the run shown and where its result sits. */
export function FreezeRun({ jobId, prefix, children }: { jobId?: string | null; prefix?: string; children: ReactNode }) {
  const t = useContext(FreezeContext);
  if (!t || !jobId) return <>{children}</>;
  return <FreezeContext.Provider value={{ ...t, jobId, prefix }}>{children}</FreezeContext.Provider>;
}

const snippet = (q: Question) => {
  const t = q.text.replace(/\s+/g, " ").trim();
  return t.length > 50 ? `${t.slice(0, 48)}…` : t;
};

function useFreezeTo(what: string) {
  const qc = useQueryClient();
  const t = useFreezeHere();
  return async (q: Question, body: Record<string, unknown>) => {
    if (!t) return;
    try {
      const a = await post<FrozenAttachment>(`/questions/${q.id}/attachments`, { job_id: t.jobId, ...body });
      qc.invalidateQueries({ queryKey: ["answers"] });
      const id = `frozen-${a.id}`;
      notifications.show({ id, color: "indigo", autoClose: 10000, message: (
        <Group gap="xs" justify="space-between" wrap="nowrap">
          <Text size="sm">{what} attached to Question {q.number}.</Text>
          <Button size="compact-xs" variant="light" data-testid="freeze-undo" onClick={async () => {
            notifications.hide(id);
            try {
              await del(`/attachments/${a.id}`);
              qc.invalidateQueries({ queryKey: ["answers"] });
            } catch (e) {
              notifyError(e);
            }
          }}>Undo</Button>
        </Group>) });
    } catch (e) {
      notifyError(e);
    }
  };
}

/** "Freeze & attach ▾" for a plot: the body says which view and how it is shown (no image). */
export function FreezePlotMenu({ body, testId }: { body: () => Record<string, unknown>; testId?: string }) {
  const t = useFreezeHere();
  const freeze = useFreezeTo("Figure");
  if (!t) return null;
  return (
    <Menu position="bottom-end" withinPortal>
      <Menu.Target>
        <Button size="compact-xs" variant="light" color="indigo" data-testid={testId ?? "freeze-plot"}>Freeze & attach ▾</Button>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Attach this plot, as shown, to</Menu.Label>
        {t.questions.map((q) => (
          <Menu.Item key={q.id} onClick={() => freeze(q, body())} data-testid={`freeze-to-${q.number}`}>
            Question {q.number}: {snippet(q)}</Menu.Item>))}
      </Menu.Dropdown>
    </Menu>
  );
}

/** A small freeze icon for one value (a result quantity or a table cell). */
export function FreezeValueIcon({ body, label, testId }: { body: () => Record<string, unknown>; label: string; testId?: string }) {
  const t = useFreezeHere();
  const freeze = useFreezeTo("Value");
  if (!t) return null;
  return (
    <Menu position="bottom-start" withinPortal>
      <Menu.Target>
        <Tooltip label={`Freeze ${label}`} withinPortal>
          <ActionIcon size="xs" variant="subtle" color="indigo" aria-label={`Freeze ${label}`} data-testid={testId}>❄</ActionIcon>
        </Tooltip>
      </Menu.Target>
      <Menu.Dropdown>
        <Menu.Label>Attach {label} to</Menu.Label>
        {t.questions.map((q) => (
          <Menu.Item key={q.id} onClick={() => freeze(q, body())} data-testid={`freeze-to-${q.number}`}>
            Question {q.number}: {snippet(q)}</Menu.Item>))}
      </Menu.Dropdown>
    </Menu>
  );
}

/** What a Plotly relayout update says about the axes: {x_range?, y_range?} (an autorange clears it). */
export function rangesFrom(update: Record<string, unknown>, prev: { x_range?: number[]; y_range?: number[] }) {
  const out = { ...prev };
  for (const ax of ["x", "y"] as const) {
    const key = `${ax}_range` as const;
    if (update[`${ax}axis.autorange`]) delete out[key];
    const lo = update[`${ax}axis.range[0]`], hi = update[`${ax}axis.range[1]`];
    const arr = update[`${ax}axis.range`] as unknown[] | undefined;
    const pair = Array.isArray(arr) ? arr : lo !== undefined && hi !== undefined ? [lo, hi] : null;
    if (pair && pair.every((v) => typeof v === "number")) out[key] = [Math.min(...(pair as number[])), Math.max(...(pair as number[]))];
  }
  return out;
}

/** A plot of a run's result that can be frozen as shown: "Freeze & attach ▾" above it (in a student's own open copy)
 *  sends the server view's id, the fixed part of the state (``state``: e.g. the sets or colouring chosen beside the
 *  plot) and what the reader did on the plot (zoom; the series shown, when ``series`` names them). ``disabled``: why
 *  this view cannot be frozen as shown (the menu is not offered then; the reason is). */
export function FreezablePlot({ viewId, state, series, seriesAs, disabled, ...plot }: {
  viewId?: string | null; state?: Record<string, unknown>; series?: string[]; disabled?: string;
  /** The curves shown as the run's view names them (e.g. "Mo" drawn as one legend entry: "Mo up", "Mo down"). */
  seriesAs?: (shown: string[]) => string[];
  data: unknown[]; layout: Record<string, unknown>; height?: number;
}) {
  const here = useFreezeHere();
  const view = useRef<{ x_range?: number[]; y_range?: number[]; series?: string[] }>({});
  const on = !!here && !!viewId;
  return (
    <Stack gap={2}>
      {on && (disabled
        ? <Group justify="flex-end"><Text size="xs" c="dimmed" data-testid="freeze-plot-off">{disabled}</Text></Group>
        : <Group justify="flex-end"><FreezePlotMenu body={() => ({ view_id: viewId, view_state: { ...(state ?? {}), ...view.current } })} /></Group>)}
      <Plot {...plot}
        onRelayout={(u) => { view.current = { ...rangesFrom(u, view.current), ...(view.current.series ? { series: view.current.series } : {}) }; }}
        onVisible={series ? (names) => {
          const shown = series.filter((n) => names.includes(n));
          const next = { ...view.current };
          if (shown.length && shown.length < series.length) next.series = seriesAs ? seriesAs(shown) : shown;
          else delete next.series;
          view.current = next;
        } : undefined} />
    </Stack>
  );
}
