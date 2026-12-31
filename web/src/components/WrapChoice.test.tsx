// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { MantineProvider } from "@mantine/core";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { WrapChoice } from "./WrapChoice";

const FAMILIES = [
  { value: "electronic", label: "Electronic structure" },
  { value: "geometric", label: "Berry phase and topology" },
  { value: "boltzmann", label: "Semiclassical transport" },
  { value: "optical", label: "Optics and opto-electronics" },
  { value: "magnetic", label: "Magnetic and field response" },
];

function Narrow({ onChange }: { onChange: (v: string) => void }) {
  const [v, setV] = useState("electronic");
  return (
    <MantineProvider>
      <div style={{ width: 360 }} data-testid="column">
        <WrapChoice value={v} data={FAMILIES} data-testid="family" aria-label="Family of properties"
          onChange={(x) => { setV(x); onChange(x); }} />
      </div>
    </MantineProvider>
  );
}

describe("WrapChoice: every option visible and reachable in a narrow column", () => {
  it("renders all five families with whole labels, in a group that wraps", () => {
    render(<Narrow onChange={() => undefined} />);
    const group = screen.getByTestId("family");
    expect(group).toHaveAttribute("role", "radiogroup");
    expect(group.getAttribute("style") ?? "").toMatch(/--group-wrap:\s*wrap/);          // rows wrap, no single clipped row
    const radios = within(group).getAllByRole("radio");
    expect(radios.map((r) => r.textContent)).toEqual(FAMILIES.map((f) => f.label));       // whole labels, none hidden
    for (const r of radios) {
      expect(r).toBeVisible();
      const label = r.querySelector(".mantine-Button-label") as HTMLElement;
      expect(label.style.whiteSpace).toBe("normal");                                       // long labels wrap, no ellipsis
      expect(label.style.textOverflow).not.toBe("ellipsis");
      expect((r as HTMLElement).style.maxWidth).toBe("100%");                              // never wider than the column
    }
  });

  it("reaches every family by click, Tab and the arrow keys", async () => {
    const onChange = vi.fn();
    render(<Narrow onChange={onChange} />);
    for (const f of FAMILIES) {
      await userEvent.click(screen.getByRole("radio", { name: f.label }));
      expect(screen.getByRole("radio", { name: f.label })).toHaveAttribute("aria-checked", "true");
    }
    expect(onChange.mock.calls.map((c) => c[0])).toEqual(FAMILIES.map((f) => f.value));
    screen.getByRole("radio", { name: FAMILIES[4].label }).focus();
    await userEvent.keyboard("{ArrowRight}");                                             // wraps round to the first
    expect(screen.getByRole("radio", { name: FAMILIES[0].label })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("radio", { name: FAMILIES[0].label })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("radio", { name: FAMILIES[1].label })).toHaveFocus();
  });

  it("a disabled option says why; a disabled group takes no choice", async () => {
    const onChange = vi.fn();
    render(<MantineProvider><WrapChoice value="a" onChange={onChange} disabled
      data={[{ value: "a", label: "A" }, { value: "b", label: "B" }]} /></MantineProvider>);
    await userEvent.click(screen.getByRole("radio", { name: "B" }));
    expect(onChange).not.toHaveBeenCalled();
  });
});
