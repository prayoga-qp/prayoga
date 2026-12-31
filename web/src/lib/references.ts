// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The References of every module (GET /api/references): numbered per module, each paper tagged with what it is the
// source for (prayoga_core/references.py TAG_LABELS: skfitter-fit, skfitter-berry, wannier-method, ...).
import { useQuery } from "@tanstack/react-query";
import { get } from "./api";

/** One entry of a References list (a module's .bib folder, read by prayoga_core.references). */
export interface Reference {
  number: number;
  key: string;
  citation: string;           // APS style, without the link
  url: string;                // DOI link ("" if none)
  tags: string[];
  used_for?: string[];        // what it is the source for (the References page shows it)
}

export type ProgramKey = "skfitter" | "wannier";
export interface ReferenceSection { key: ProgramKey; program: string; references: Reference[] }

/** ``publicPage``: the same sections without signing in (GET /api/public/references; the public References page). */
export function useReferences(publicPage = false) {
  const path = publicPage ? "/public/references" : "/references";
  return useQuery({ queryKey: ["references", path], queryFn: () => get<ReferenceSection[]>(path), staleTime: 60 * 60 * 1000 });
}

/** The program's papers carrying ``tag`` (in their numbered order); [] while loading or when there are none. */
export function tagged(sections: ReferenceSection[] | undefined, program: ProgramKey, tag: string): Reference[] {
  return sections?.find((s) => s.key === program)?.references.filter((r) => r.tags.includes(tag)) ?? [];
}

/** Hook form of {@link tagged}. */
export function useTagged(program: ProgramKey, tag: string): Reference[] {
  return tagged(useReferences().data, program, tag);
}
