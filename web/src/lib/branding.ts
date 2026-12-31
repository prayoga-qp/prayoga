// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
/** PRAYOGA's name and expansion for the web app - the same data as branding/prayoga_branding (Python) and
 *  web/public/branding.json (the static pages); tests/test_branding_expansion.py checks the three agree.
 *
 *  Running text: EXPANSION as it is. Where the acronym is the point: the letters of EXPANSION_MARKS in the accent
 *  colour or bold ("Yo" is two letters; never capitalise the "o"). Render with <Expansion marked /> or
 *  expansionSegments(), never with hand-written markup. */
export const NAME = "PRAYOGA";
export const EXPANSION = "Platform for Research and Academia: Yoga of Gyana and Application";
/** [start, end) character ranges of EXPANSION whose letters spell PRAYOGA: P, R, A, Yo, G, A. */
export const EXPANSION_MARKS: ReadonlyArray<readonly [number, number]> = [[0, 1], [13, 14], [26, 27], [36, 38], [44, 45], [54, 55]];

/** Licence, copyright and where the source is (prayoga_branding's LICENSE_SPDX, COPYRIGHT_NOTICE, SOURCE_URL). */
export const LICENSE_SPDX = "AGPL-3.0-or-later";
export const COPYRIGHT_NOTICE = "Copyright (C) 2026 Indian Institute of Technology Bombay";
export const SOURCE_URL = "https://github.com/prayoga-qp/prayoga";
/** Before the public release (the web server's PRAYOGA_PUBLIC_RELEASE, default false) the app links neither the
 *  repository nor PyPI, the images or the DOI. */
export const PRE_RELEASE_NOTE = "PRAYOGA v1.0 - public release coming soon (source under AGPL-3.0 after institutional approval)";

let publicRelease: Promise<boolean> | null = null;
/** Whether the public release is out: the web server's /site/public-release ("true" or "false"); false when it does
 *  not answer (the development server, an older web image). Asked once per page load. */
export function fetchPublicRelease(): Promise<boolean> {
  publicRelease ??= fetch("/site/public-release").then((r) => (r.ok ? r.text() : "false"))
    .then((t) => t.trim() === "true").catch(() => false);
  return publicRelease;
}
/** For tests: forget the answer. */
export function resetPublicRelease() { publicRelease = null; }

/** The tagline and the credit line (prayoga_branding's TAGLINE, CREDIT_LINE): the Hub supports the project, the
 *  copyright holder is COPYRIGHT_NOTICE's - never word the credit as ownership. */
export const TAGLINE = "Made in India, Made for the World";
export const CREDIT_LINE = "Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India";

export type Segment = { text: string; marked: boolean };

/** EXPANSION cut into pieces at the mark ranges, in order. */
export function expansionSegments(text: string = EXPANSION, marks = EXPANSION_MARKS): Segment[] {
  const out: Segment[] = [];
  let pos = 0;
  for (const [a, b] of marks) {
    if (a > pos) out.push({ text: text.slice(pos, a), marked: false });
    out.push({ text: text.slice(a, b), marked: true });
    pos = b;
  }
  if (pos < text.length) out.push({ text: text.slice(pos), marked: false });
  return out;
}
