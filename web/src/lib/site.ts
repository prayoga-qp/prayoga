// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The site type (groups G1): PRAYOGA_SITE = research | edu | both, from GET /api/site (open before signing in).
// research: no Classes, Study or marking (menus hidden, pages say so; the server answers 404), no tick boxes at
// sign-up, no teacher request; edu: new accounts are students; both: as before.
import { useQuery } from "@tanstack/react-query";
import { get } from "./api";

export type SiteType = "research" | "edu" | "both";
export interface SiteInfo { type: SiteType; label: string; classes: boolean; student_signup: boolean; teacher_request: boolean;
  students_by_default: boolean }

/** Until the answer comes (or when it fails): "both", the live site's type and the behaviour before site types. */
export const DEFAULT_SITE: SiteInfo = { type: "both", label: "Research and education", classes: true, student_signup: true,
  teacher_request: true, students_by_default: false };

export function useSite(): SiteInfo {
  const q = useQuery({ queryKey: ["site"], queryFn: () => get<SiteInfo>("/site"), staleTime: Infinity, retry: false });
  return q.data && typeof q.data === "object" && "type" in q.data ? q.data : DEFAULT_SITE;
}
