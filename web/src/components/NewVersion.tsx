// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// After an update on the server a browser may still run the older app (a page left open, or one its cache kept): it
// then lacks pages the server's notices link to and shows old text. The app compares its own build id with the
// server's /build.json (never cached) when it starts, every five minutes and when the window comes back, and offers
// to reload when they differ. Without /build.json (the development server) nothing is shown.
import { Alert, Button, Group, Text } from "@mantine/core";
import { useEffect, useState } from "react";

export async function serverBuild(): Promise<string | null> {
  try {
    const r = await fetch("/build.json", { cache: "no-store" });
    if (!r.ok) return null;
    const b = (await r.json()) as { build?: string };
    return typeof b.build === "string" ? b.build : null;
  } catch {
    return null;
  }
}

export function NewVersionBanner({ build = __WEB_BUILD__ }: { build?: string }) {
  const [stale, setStale] = useState(false);
  useEffect(() => {
    let on = true;
    const check = () => serverBuild().then((b) => { if (on && b && b !== build) setStale(true); });
    check();
    const t = window.setInterval(check, 5 * 60 * 1000);
    window.addEventListener("focus", check);
    return () => { on = false; window.clearInterval(t); window.removeEventListener("focus", check); };
  }, [build]);
  if (!stale) return null;
  return (
    <Alert color="indigo" p="xs" mb="sm" data-testid="new-version">
      <Group justify="space-between" gap="xs">
        <Text size="sm">PRAYOGA was updated on the server. Reload to use the new version.</Text>
        <Button size="compact-sm" onClick={() => window.location.reload()}>Reload</Button>
      </Group>
    </Alert>
  );
}
