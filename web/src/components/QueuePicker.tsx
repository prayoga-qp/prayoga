// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The Queue control of the DFT page's Run section and the Wannier page's Run step (1.0.1).
import { Group, SegmentedControl, Text } from "@mantine/core";
import { fmtQueueLoad, type QeStatus, type QueueChoice } from "../lib/qe";

/** The Run section's Queue (1.0.1): Automatic / Main / Small, with each queue's load. Shown only when the user may
 * choose (status.queue_choice); Small is refused by the Check when the run needs more memory than it has. */
export function QueuePicker({ value, onChange, loads }: { value: QueueChoice; onChange: (v: QueueChoice) => void;
  loads?: QeStatus["queues"] }) {
  return (
    <Group gap="sm" align="center" data-testid="qe-queue-choice">
      <Text size="sm">Queue</Text>
      <SegmentedControl size="xs" value={value} onChange={(v) => onChange(v as QueueChoice)} aria-label="Queue" data={[
        { value: "auto", label: "Automatic" }, { value: "main", label: "Main" },
        ...(loads?.small !== null ? [{ value: "small", label: "Small" }] : [])]} />
      {loads && <Text size="xs" c="dimmed" data-testid="qe-queue-loads">Main: {fmtQueueLoad(loads.main)}
        {loads.small ? ` · Small: ${fmtQueueLoad(loads.small)}` : ""}</Text>}
    </Group>
  );
}
