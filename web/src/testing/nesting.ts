// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// React's warnings about invalid HTML nesting ("In HTML, <div> cannot be a descendant of <p>"): test-setup.ts fails the
// test that rendered such markup.
const NESTING = /cannot be a descendant of|cannot contain a nested|cannot be a child of/;

/** The first line of a console.error call when it is React's invalid-nesting warning, else null. */
export function nestingWarning(args: unknown[]): string | null {
  const [first, ...rest] = args.map((a) => (typeof a === "string" ? a : String(a)));
  let i = 0;
  const text = String(first ?? "").replace(/%s/g, () => (i < rest.length ? rest[i++] : "%s")) + " " + rest.slice(i).join(" ");
  return NESTING.test(text) ? text.split("\n")[0] : null;
}
