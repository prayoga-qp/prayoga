// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { Text, type TextProps } from "@mantine/core";
import { EXPANSION, expansionSegments } from "../lib/branding";

/** PRAYOGA's expansion. ``marked``: the letters that make up PRAYOGA in the accent colour and bold (where the
 *  acronym is the point); otherwise plain running text. Built from lib/branding's ranges, not hand-written. */
export function Expansion({ marked = false, ...props }: { marked?: boolean } & TextProps) {
  if (!marked) return <Text {...props}>{EXPANSION}</Text>;
  return (
    <Text {...props} aria-label={EXPANSION} data-testid="expansion">
      {expansionSegments().map((s, i) =>
        s.marked ? <Text key={i} span inherit fw={700} c="var(--mantine-primary-color-filled)" data-mark="">{s.text}</Text>
                 : <span key={i}>{s.text}</span>)}
    </Text>
  );
}
