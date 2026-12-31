// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Shared by the tests. Every test may take 20 s (vite.config.ts testTimeout); the few that wait on autosave delays or
// type a lot, and took more than about 0.8 s here, get SLOW_TEST: a full run on a loaded Windows machine is up to 20x slower.
export const SLOW_TEST = { timeout: 60_000 };
