// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// NumberField: every number a person types in the app (21 Dec 2026). Mantine's NumberInput and the pattern
// "value={x} onChange={parse}" rewrote the field from the parsed value on every keystroke, so "1e-12" became "0.12"
// on its way (1e-1 -> 0.1, then "0.12"), and some decimals could not be typed in one go. NumberField keeps what is
// typed as text while it is typed, passes on each COMPLETE number at once (so forms and checks follow), never rewrites
// the text from the value while the field has the focus, and never rounds or clamps: a value it cannot accept stays in
// the field with the reason, and marks the page's numbers as not all valid (useNumbersValid: Run / Save wait).
//
// Its props follow Mantine's NumberInput (onChange gets a number, or "" when emptied), so swapping one for the other
// keeps a field's handler; step, decimalScale, hideControls and thousandSeparator are accepted and ignored (no
// arrows, no scroll-wheel changes, no rounding).
import { TextInput, type TextInputProps } from "@mantine/core";
import { useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode } from "react";

/** A whole number as written: 1e-12, 1E-12, 1.0e-12, -3.5, .5, 5., +2, 0.000000000001 (also Fortran's 1d-12). */
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eEdD][+-]?\d+)?$/;
/** Text on its way to a number: "-", ".", "1e", "1e-", "1.0E+" ... */
const PARTIAL = /^[+-]?(\d+\.?\d*|\.\d*)?([eEdD][+-]?\d*)?$/;

/** The number in `text` (trimmed; a Fortran d exponent read as e), or null when it is not one. */
export function parseNumber(text: string): number | null {
  const t = text.trim();
  if (!NUMBER.test(t)) return null;
  const x = Number(t.replace(/[dD]/, "e"));
  return Number.isFinite(x) ? x : null;
}

/** A number as the field shows it when it is not being typed: 1e-12 rather than 0.000000000001. */
export function formatNumber(x: number): string {
  if (x !== 0 && (Math.abs(x) < 1e-3 || Math.abs(x) >= 1e15)) return x.toExponential().replace("e+", "e");
  return String(x);
}

/** Why `text` is not an acceptable value ("" when it is, or when it is empty). */
export function numberProblem(text: string, o: { integer?: boolean; min?: number; max?: number; positive?: boolean } = {}): string {
  const t = text.trim();
  if (!t) return "";
  const x = parseNumber(t);
  if (x === null) return PARTIAL.test(t) ? "not a complete number yet" : "not a number (e.g. 0.5, -3, 1e-12)";
  if (o.integer && !Number.isInteger(x)) return "a whole number";
  if (o.positive && !(x > 0)) return "a positive number";
  if (o.min != null && x < o.min) return `at least ${formatNumber(o.min)}`;
  if (o.max != null && x > o.max) return `at most ${formatNumber(o.max)}`;
  return "";
}

const same = (a: number, b: number) => a === b || Math.abs(a - b) <= 1e-12 * Math.max(Math.abs(a), Math.abs(b));

// == the page's bad numbers ========================================================================================
// One store for the whole page (no provider needed): the fields report into it, the Run / Save buttons read it.
const badFields = new Set<string>();
const listeners = new Set<() => void>();
function report(id: string, isBad: boolean) {
  if (badFields.has(id) === isBad) return;
  if (isBad) badFields.add(id); else badFields.delete(id);
  listeners.forEach((l) => l());
}
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const badCount = () => badFields.size;

/** False while any number field on the page holds a value it does not accept: Run / Save buttons wait for it. */
export function useNumbersValid(): boolean {
  return useSyncExternalStore(subscribe, badCount, badCount) === 0;
}

/** The reason a Run / Save button waits, for its tooltip ("" when every number is accepted). */
export const NUMBERS_INVALID = "A number field holds a value that is not accepted (shown in red): correct it first";

export interface NumberFieldProps extends Omit<TextInputProps, "value" | "onChange" | "type" | "defaultValue"> {
  /** the stored number ("" / null / undefined: empty) */
  value: number | string | null | undefined;
  /** each complete, acceptable number as it is typed, and "" when the field is emptied */
  onChange?: (value: number | "") => void;
  min?: number;
  max?: number;
  /** whole numbers only (as allowDecimal={false}) */
  integer?: boolean;
  /** above zero (a threshold, a tolerance) */
  positive?: boolean;
  allowDecimal?: boolean;
  /** shown after the number (when there is no rightSection) */
  unit?: ReactNode;
  // Mantine NumberInput props kept for a drop-in swap; ignored (no arrows, no wheel, never rounded)
  step?: number;
  decimalScale?: number;
  hideControls?: boolean;
  thousandSeparator?: string | boolean;
}

export function NumberField({ value, onChange, min, max, integer, positive, allowDecimal, unit, step: _step, decimalScale: _ds,
  hideControls: _hc, thousandSeparator: _ts, error, rightSection, onBlur, onFocus, onKeyDown, ...rest }: NumberFieldProps) {
  const whole = integer || allowDecimal === false;
  const current = typeof value === "number" && Number.isFinite(value) ? value
    : typeof value === "string" && value.trim() !== "" ? parseNumber(value) : null;
  const [text, setText] = useState(current != null ? formatNumber(current) : "");
  const [focused, setFocused] = useState(false);
  const [touched, setTouched] = useState(false);
  const [refused, setRefused] = useState("");
  const textRef = useRef(text);
  textRef.current = text;
  // the value changed from outside (another control, a preset, a loaded recipe): show it - unless it is being typed
  // (then the change is the field's own, from what is typed: the text stays as typed)
  const prev = useRef(current);
  useEffect(() => {
    const was = prev.current;
    if (was === current || (was != null && current != null && same(was, current))) return;
    prev.current = current;
    if (focused) return;
    const shown = parseNumber(textRef.current);
    if (current == null) {
      if (shown !== null) setText("");
    } else if (shown === null || !same(shown, current)) setText(formatNumber(current));
  }, [current, focused]);

  const problem = numberProblem(text, { integer: whole, min, max, positive });
  const partial = problem === "not a complete number yet";
  const shownProblem = problem && (!partial || !focused) ? (partial ? "not a complete number" : problem) : refused;
  const bad = !!problem && (!partial || !focused || touched) ? true : !!refused;
  const id = useId();
  useEffect(() => { report(id, bad); }, [id, bad]);
  useEffect(() => () => report(id, false), [id]);

  const commit = (t: string) => {
    if (t.trim() === "") { onChange?.(""); return; }
    if (numberProblem(t, { integer: whole, min, max, positive })) return;
    onChange?.(parseNumber(t)!);
  };
  // after the field is left: the handler may not take what was typed (an empty field it needs, a value it refuses)
  useEffect(() => {
    if (focused || !touched) return;
    const t = text.trim();
    if (t === "") setRefused(current != null ? "a number is needed here" : "");
    else if (!problem) {
      const x = parseNumber(t)!;
      setRefused(current == null || !same(x, current) ? `not accepted here (the value stays ${current == null ? "empty" : formatNumber(current)})` : "");
    } else setRefused("");
  }, [focused, touched, current, text, problem]);

  return (
    <TextInput {...rest} type="text" inputMode="decimal" autoComplete="off" value={text}
      error={error || shownProblem || undefined}
      rightSection={rightSection ?? (unit != null ? unit : undefined)}
      onFocus={(e) => { setFocused(true); setRefused(""); onFocus?.(e); }}
      onBlur={(e) => { setFocused(false); setTouched(true); onBlur?.(e); }}
      onKeyDown={(e) => { if (e.key === "Enter") commit(textRef.current); onKeyDown?.(e); }}
      onChange={(e) => { const t = e.currentTarget.value; setText(t); setTouched(false); setRefused(""); commit(t); }}
      onWheel={(e) => (e.currentTarget as HTMLInputElement).blur()} />
  );
}
