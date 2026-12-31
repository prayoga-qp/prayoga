// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A shared project on the web (collaboration C4): what the user's role allows (the server's `can`, read by the pages to
// show or hide controls; the server checks every request anyway) and saving the project's set-up with its version, so
// that two editors do not overwrite each other's set-up without seeing it.
import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useRef } from "react";
import { NUMBERS_INVALID, useNumbersValid } from "../components/NumberField";
import { ApiError, patch, type Project, type ProjectAction, type ProjectDetail, type ProjectRole } from "./api";

export interface ProjectAccess {
  role: ProjectRole | null | undefined;     // undefined: an older server (everything allowed, as before)
  can: (action: ProjectAction) => boolean;
  /** false while a number field on the page holds a value it does not accept (NumberField): Run waits */
  numbersValid?: boolean;
}

export function accessOf(project: Pick<ProjectDetail, "my_role" | "can"> | undefined): ProjectAccess {
  return {
    role: project?.my_role,
    can: (a) => (project?.can ? !!project.can[a] : true),
  };
}

export const ProjectAccessContext = createContext<ProjectAccess>(accessOf(undefined));

/** What the user may do in the project shown (ProjectDetail provides it; outside a project: everything). */
export function useProjectAccess(): ProjectAccess {
  const access = useContext(ProjectAccessContext);
  const numbersValid = useNumbersValid();
  return numbersValid ? access : { ...access, numbersValid };
}

/** Why a control is off for the user's role (for a tooltip), or null when it is allowed. */
export function roleNote(access: ProjectAccess, action: ProjectAction): string | null {
  if (access.can(action)) return action === "run" && access.numbersValid === false ? NUMBERS_INVALID : null;
  return access.role === "viewer" ? "You can view this project: its owner can make you an editor to change or run it."
    : access.role === "editor" ? "Only the project's owner can do this." : "Not allowed for your role in this project.";
}

export type SettingsConflict = { message: string; changed_by?: string | null };

/** Save the project's whole set-up (``settings``) with the version this page loaded (and each save returned), one save
 * at a time. A save refused because someone else saved in between (409) calls ``onConflict`` once and stops saving
 * from this page until it is loaded again; a role that may not change the set-up does not save at all. */
export function useSettingsSaver(project: ProjectDetail, onConflict: (c: SettingsConflict) => void) {
  const qc = useQueryClient();
  const version = useRef<number | undefined>(project.settings_version);
  const chain = useRef<Promise<void>>(Promise.resolve());
  const stopped = useRef(false);
  const allowed = accessOf(project).can("edit_settings");
  const conflict = useRef(onConflict);
  conflict.current = onConflict;
  return useCallback((settings: Record<string, unknown>) => {
    if (!allowed || stopped.current) return;
    chain.current = chain.current.then(() =>
      patch<Project>(`/projects/${project.id}`, { settings, ...(version.current != null ? { settings_version: version.current } : {}) })
        .then((p) => {
          if (p?.settings_version != null) version.current = p.settings_version;
          qc.invalidateQueries({ queryKey: ["project", project.id] });
        })
        .catch((e) => {
          if (e instanceof ApiError && e.status === 409 && !stopped.current) {
            stopped.current = true;
            conflict.current({ message: e.message });
          }
        }));
  }, [project.id, allowed, qc]);
}
