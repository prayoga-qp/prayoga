// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// NumberField (21 Dec 2026): typed keystroke by keystroke into a controlled field, every written form of a number
// stays as typed and arrives as the right value; a bad value is shown and blocks the page's Run / Save; nothing is
// rounded, clamped or rewritten while typing.
import { Button, MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { vi } from "vitest";
import { formatNumber, NumberField, numberProblem, parseNumber, useNumbersValid } from "./NumberField";

/** A field as the app uses one: the parent keeps the number (Mantine's NumberInput contract: number or ""). */
function Harness({ start = null as number | null, seen, ...props }: { start?: number | null; seen?: (v: number | "") => void;
  integer?: boolean; min?: number; max?: number; keep?: "empty-ok" | "number-only" }) {
  const [v, setV] = useState<number | null>(start);
  const valid = useNumbersValid();
  return (
    <>
      <NumberField label="x" value={v ?? ""} integer={props.integer} min={props.min} max={props.max}
        onChange={(x) => { seen?.(x); if (x === "") { if (props.keep !== "number-only") setV(null); } else setV(x); }} />
      <span data-testid="stored">{v === null ? "empty" : String(v)}</span>
      <Button disabled={!valid} data-testid="run">Run</Button>
    </>
  );
}
const wrap = (ui: React.ReactNode) => render(<MantineProvider>{ui}</MantineProvider>);
const field = () => screen.getByRole("textbox", { name: "x" }) as HTMLInputElement;

describe("parse and format", () => {
  it("reads every written form, refuses the rest", () => {
    for (const [t, x] of [["1e-12", 1e-12], ["1E-12", 1e-12], ["1.0e-12", 1e-12], ["-3.5", -3.5], [".5", 0.5], ["5.", 5],
      ["0.000000000001", 1e-12], ["+2", 2], ["1d-4", 1e-4], [" 7 ", 7]] as const) expect(parseNumber(t)).toBe(x);
    for (const t of ["", "-", ".", "1e", "1e-", "e5", "1,5", "abc", "1e-12x", "--1"]) expect(parseNumber(t)).toBeNull();
    expect(formatNumber(1e-12)).toBe("1e-12");
    expect(formatNumber(0.001)).toBe("0.001");
    expect(formatNumber(2.5e20)).toBe("2.5e20");
    expect(numberProblem("1e-")).toBe("not a complete number yet");
    expect(numberProblem("1,5")).toMatch(/not a number/);
    expect(numberProblem("2.5", { integer: true })).toBe("a whole number");
    expect(numberProblem("0", { min: 1 })).toBe("at least 1");
    expect(numberProblem("1e9", { max: 300 })).toBe("at most 300");
  });
});

describe("NumberField: typed keystroke by keystroke", () => {
  for (const [typed, value] of [["1e-12", 1e-12], ["1E-12", 1e-12], ["1.0e-12", 1e-12], ["-3.5", -3.5], [".5", 0.5],
    ["0.000000000001", 1e-12], ["120", 120], ["2.5e3", 2500]] as const) {
    it(`"${typed}" stays as typed and arrives as ${value}`, async () => {
      const seen = vi.fn();
      wrap(<Harness seen={seen} />);
      const user = userEvent.setup();
      await user.click(field());
      for (let i = 0; i < typed.length; i++) {
        await user.keyboard(typed[i]);
        expect(field().value).toBe(typed.slice(0, i + 1));                  // never rewritten while typing
      }
      expect(seen).toHaveBeenLastCalledWith(value);
      expect(screen.getByTestId("stored").textContent).toBe(String(value));
      await user.tab();
      expect(field().value).toBe(typed);                                      // what was typed stays after leaving
      expect(field()).not.toHaveAttribute("aria-invalid", "true");
      expect(screen.getByTestId("run")).toBeEnabled();
      for (const v of seen.mock.calls.map((c) => c[0])) expect(typeof v === "number" || v === "").toBe(true);  // never a string
    });
  }

  it("1e-12 does not pass through 0.12 (the bug of the old fields)", async () => {
    const seen = vi.fn();
    wrap(<Harness start={1e-9} seen={seen} />);
    const user = userEvent.setup();
    await user.clear(field());
    await user.type(field(), "1e-12");
    expect(seen.mock.calls.map((c) => c[0])).toEqual(["", 1, 1e-1, 1e-12]);   // 1, then 1e-1 (complete numbers), then 1e-12
    expect(field().value).toBe("1e-12");
  });

  it("a value from outside is shown in its short form; not while the field is being typed", async () => {
    function Outside() {
      const [v, setV] = useState<number | "">(0.5);
      return <><NumberField label="x" value={v} onChange={setV} /><Button onClick={() => setV(1e-12)}>preset</Button></>;
    }
    wrap(<Outside />);
    expect(field().value).toBe("0.5");
    await userEvent.click(screen.getByText("preset"));
    expect(field().value).toBe("1e-12");
  });

  it("a bad value is shown next to the field, blocks Run, and is never sent or rounded", async () => {
    const seen = vi.fn();
    wrap(<Harness start={3} seen={seen} integer min={1} max={300} />);
    const user = userEvent.setup();
    for (const [typed, msg] of [["2.5", "a whole number"], ["0", "at least 1"], ["1e9", "at most 300"], ["1,5", "not a number"],
      ["1e-", "not a complete number"]] as const) {
      seen.mockClear();
      await user.clear(field());
      await user.type(field(), typed);
      await user.tab();
      expect(field().value).toBe(typed);                                      // kept as typed, not clamped or rounded
      expect(screen.getByText(new RegExp(msg))).toBeInTheDocument();
      expect(screen.getByTestId("run")).toBeDisabled();
      const bad = parseNumber(typed);                                         // the refused value itself is never sent
      expect(seen.mock.calls.some((c) => bad !== null && c[0] === bad)).toBe(false);
    }
    await user.clear(field());
    await user.type(field(), "42");
    await user.tab();
    expect(screen.getByTestId("run")).toBeEnabled();
    expect(screen.getByTestId("stored").textContent).toBe("42");
  });

  it("empty: 'auto' where the field allows it; an error where it needs a number", async () => {
    const user = userEvent.setup();
    const { unmount } = wrap(<Harness start={5} />);
    await user.clear(field());
    await user.tab();
    expect(screen.getByTestId("stored").textContent).toBe("empty");
    expect(screen.getByTestId("run")).toBeEnabled();
    unmount();
    wrap(<Harness start={5} keep="number-only" />);                          // the handler ignores "": the field says so
    await user.clear(field());
    await user.tab();
    expect(screen.getByText(/a number is needed here/)).toBeInTheDocument();
    expect(screen.getByTestId("run")).toBeDisabled();
  });

  it("Mantine NumberInput's props are accepted and change nothing (no rounding by decimalScale)", async () => {
    function Old() {
      const [v, setV] = useState<number | "">("");
      return <><NumberField label="x" value={v} onChange={setV} step={0.5} decimalScale={2} hideControls allowDecimal />
        <span data-testid="stored">{String(v)}</span></>;
    }
    wrap(<Old />);
    await userEvent.type(field(), "0.123456789");
    expect(screen.getByTestId("stored").textContent).toBe("0.123456789");
  });
});
