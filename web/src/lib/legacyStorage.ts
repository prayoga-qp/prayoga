// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// COMPAT(prayog): browser storage keys from before the PRAYOG -> PRAYOGA rename ("prayog.<rest>" -> "prayoga.<rest>").
// A value kept under the old key is moved to the new key the first time it is read. Remove one release after the
// rename (docs/RENAME_PRAYOGA.md).

/** The new key's value; if only the old key ("prayog." + the same rest) has one, it is moved to the new key first. */
export function getMoved(storage: Storage | null | undefined, key: string): string | null {
  if (!storage) return null;
  try {
    const value = storage.getItem(key);
    if (value !== null || !key.startsWith("prayoga.")) return value;
    const old = "prayog." + key.slice("prayoga.".length);
    const legacy = storage.getItem(old);
    if (legacy === null) return null;
    storage.setItem(key, legacy);
    storage.removeItem(old);
    return legacy;
  } catch {
    return null;
  }
}
