// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Course packages (groups G9; docs/guide/PACKAGES.md): the libraries the user reads and the packages in them.

export type Library = "user" | "group" | "site";

export interface LibraryInfo { library: Library; group_id: string | null; name: string; can_add: boolean }

export interface PackageItem { key: string; title: string; start: { example?: string; project?: string } | null;
  questions: number; marks: number }

export interface PackageInfo {
  id: string; library: Library; group_id: string | null; group: string | null; mine: boolean;
  key: string; version: number; title: string; author: string; licence: string; description: string;
  size: number; sha256: string; uploaded_by: string | null; uploaded_at: string;
  assignments: PackageItem[]; can_delete: boolean;
}

export interface PackagesView { libraries: LibraryInfo[]; packages: PackageInfo[] }

export const PACKAGE_SUFFIX = ".prayoga-course";

/** The library's id in the lists: "user", "site" or "group:<id>". */
export const libraryId = (x: { library: Library; group_id: string | null }) =>
  x.library === "group" ? `group:${x.group_id}` : x.library;

/** The query string that names a library for an upload. */
export const libraryQuery = (id: string) =>
  id.startsWith("group:") ? `library=group&group_id=${encodeURIComponent(id.slice(6))}` : `library=${id}`;

export const packageFileName = (p: Pick<PackageInfo, "key" | "version">) => `${p.key}-v${p.version}${PACKAGE_SUFFIX}`;
