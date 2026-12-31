// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The frame of the app's pages that are open without signing in (/references, /manual): the logo back to the about page,
// "Sign in", and the about text (credit line, contact, licence) at the foot.
import { Anchor, AppShell, Button, Container, Group } from "@mantine/core";
import type { ReactNode } from "react";
import { ABOUT_PAGE, AboutText } from "./Layout";

/** Paths the app shows to everyone, signed in or not (signed in: in the usual layout): the references, and the manual
 *  with its pages (G10). */
export const PUBLIC_PATHS = ["/references", "/manual"];

export function isPublicPath(pathname: string): boolean {
  const p = pathname.replace(/\/+$/, "");
  return PUBLIC_PATHS.includes(p) || /^\/manual\/[A-Za-z0-9_-]+$/.test(p);
}

export function PublicLayout({ children }: { children: ReactNode }) {
  return (
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Anchor href={ABOUT_PAGE} underline="never" c="inherit" fw={700} data-testid="public-home">
            <Group gap={8}><img src="/logo.png" alt="" height={34} style={{ display: "block" }} />PRAYOGA</Group>
          </Anchor>
          <Group gap="sm">
            <Anchor href="/manual" size="sm" data-testid="public-manual">Manual</Anchor>
            <Button component="a" href="/login" size="xs" data-testid="public-sign-in">Sign in</Button>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Container size="lg">
          {children}
          <AboutText />
        </Container>
      </AppShell.Main>
    </AppShell>
  );
}
