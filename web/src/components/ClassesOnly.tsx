// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The pages of classes, assignments and the research study: on a research site (groups G1) they do not exist.
import { Alert } from "@mantine/core";
import type { ReactNode } from "react";
import { useSite } from "../lib/site";

export function ClassesOnly({ children }: { children: ReactNode }) {
  const site = useSite();
  if (!site.classes) {
    return <Alert color="gray" title="Not on this site" data-testid="no-classes">This is a research site: it has no classes,
      assignments or research studies.</Alert>;
  }
  return <>{children}</>;
}
