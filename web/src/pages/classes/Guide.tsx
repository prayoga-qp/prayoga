// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A question's marking guide on a submission's page and in the marking panel (19 Dec 2026).
import { Button, Card, Collapse, Text } from "@mantine/core";
import { useState } from "react";
import { Markdown } from "../../components/Markdown";

/** A question's marking guide where marking happens (19 Dec): folded until opened. ``print``: printed too (the
 *  student sees it per the assignment's setting); otherwise left out of the print. */
export function GuideBox({ guide, number, print = false }: { guide: string; number: number; print?: boolean }) {
  const [open, setOpen] = useState(false);
  const body = <Card withBorder bg="var(--mantine-color-gray-light)" p="xs" mt={4}>
    <Text size="xs" fw={600} c="dimmed">Marking guide</Text><Markdown source={guide} math /></Card>;
  return (
    <div data-testid={`guide-${number}`}>
      <div className="prayoga-noprint">
        <Button size="compact-xs" variant="subtle" px={0} onClick={() => setOpen((x) => !x)} data-testid={`guide-toggle-${number}`}>
          {open ? "Hide the marking guide" : "Show the marking guide"}</Button>
        <Collapse in={open}>{body}</Collapse>
      </div>
      {print && <div className="prayoga-print-only">{body}</div>}
    </div>
  );
}

