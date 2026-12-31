// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// One choice out of a few, as buttons that wrap onto further rows: every option stays visible and reachable at any
// width, with its whole label (a long label wraps inside its button; nothing is cut off or hidden). Use it instead of
// a SegmentedControl where the options can be many or long (a step's narrow left column, a list that grows).
import { Button, Group, Tooltip } from "@mantine/core";
import type { KeyboardEvent, ReactNode } from "react";

export interface WrapChoiceItem {
  value: string;
  label: string;
  disabled?: boolean;
  /** shown on hover (e.g. why an option is disabled) */
  tooltip?: ReactNode;
}

export function WrapChoice({ value, onChange, data, size = "xs", disabled = false, ...rest }: {
  value: string | null | undefined;
  onChange: (value: string) => void;
  data: WrapChoiceItem[];
  size?: "xs" | "sm";
  disabled?: boolean;
  "aria-label"?: string;
  "data-testid"?: string;
}) {
  const enabled = data.filter((d) => !d.disabled && !disabled);
  // arrow keys move the choice, as in a radio group (Tab reaches every button as well)
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!step || !enabled.length) return;
    e.preventDefault();
    const i = enabled.findIndex((d) => d.value === value);
    const next = enabled[(i + step + enabled.length) % enabled.length];
    onChange(next.value);
    (e.currentTarget.querySelector(`[data-value="${CSS.escape(next.value)}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <Group gap={6} wrap="wrap" role="radiogroup" aria-label={rest["aria-label"]} data-testid={rest["data-testid"]}
      onKeyDown={onKey} style={{ rowGap: 6 }}>
      {data.map((d) => {
        const active = d.value === value;
        const button = (
          <Button key={d.value} size={size} radius="xl" variant={active ? "filled" : "default"} role="radio" aria-checked={active}
            data-value={d.value} disabled={disabled || d.disabled} onClick={() => onChange(d.value)}
            styles={{ root: { height: "auto", minHeight: size === "xs" ? 26 : 32, paddingBlock: 3, maxWidth: "100%" },
              label: { whiteSpace: "normal", textAlign: "center", lineHeight: 1.25, overflow: "visible" } }}>
            {d.label}
          </Button>
        );
        return d.tooltip ? <Tooltip key={d.value} label={d.tooltip} multiline w={280}><span>{button}</span></Tooltip> : button;
      })}
    </Group>
  );
}
