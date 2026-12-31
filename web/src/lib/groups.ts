// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Groups (G3-G5): an institute, lab or department with its group admins; the API under /api/groups and
// /api/admin/groups. A group admin uses the Admin page within their groups (G4).
import type { Me, UserGroup } from "./api";

export interface GroupInfo {
  id: string; name: string; kind: "institute" | "lab" | "department"; email_domains: string[]; approval_required: boolean;
  created_at: string; members?: number; pending?: number; students?: number; admins?: string[];
}
export interface GroupListed extends GroupInfo { membership: GroupMemberInfo | null; manage: boolean }
export interface GroupMemberInfo {
  user_id: number; name: string; email: string; status: "active" | "pending"; student_only: boolean; group_admin: boolean;
  teacher: boolean; study_coordinator: boolean; joined_by: string; approved_at: string | null; created_at: string;
  account_pending?: boolean;     // the account waits for approval too: approving the membership approves it (19 Dec)
}

export const GROUP_KINDS = [{ value: "institute", label: "Institute" }, { value: "lab", label: "Lab" },
  { value: "department", label: "Department" }];

/** The groups ``me`` administers (active group-admin memberships). */
export function adminGroups(me: Me | undefined): UserGroup[] {
  return (me?.groups ?? []).filter((g) => g.status === "active" && g.group_admin);
}

/** A site admin, or a group admin of some group: may open the Admin page. */
export function canAdminister(me: Me | undefined): boolean {
  return me?.role === "admin" || adminGroups(me).length > 0;
}

/** "Student-only member", "Group admin, Teacher" ... - the roles of a membership in words. */
export function roleWords(g: Pick<UserGroup, "status" | "student_only" | "group_admin" | "teacher" | "study_coordinator">): string[] {
  if (g.status === "pending") return ["waiting for approval"];
  if (g.student_only) return ["student-only member"];
  const out = [g.group_admin && "group admin", g.teacher && "Teacher", g.study_coordinator && "Study coordinator"]
    .filter(Boolean) as string[];
  return out.length ? out : ["member"];
}
