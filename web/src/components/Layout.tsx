// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
import { Alert, Anchor, AppShell, Badge, Burger, Group, Indicator, Menu, NavLink, Popover, Stack, Text, UnstyledButton } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink as RouterLink, useLocation } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { get, type Project } from "../lib/api";
import { useAuth } from "../lib/auth";
import { MODULES, modulePath, moduleOfProduct, type ModuleSlug } from "../lib/modules";
import { useMe } from "../lib/hooks";
import { Expansion } from "./Expansion";
import { NewVersionBanner } from "./NewVersion";
import { COPYRIGHT_NOTICE, fetchPublicRelease, LICENSE_SPDX, PRE_RELEASE_NOTE, SOURCE_URL } from "../lib/branding";
import { useSite } from "../lib/site";
import { canAdminister } from "../lib/groups";

/** Where users write for help (server: PRAYOGA_SUPPORT_EMAIL). */
export const SUPPORT_EMAIL = "support@prayoga-qp.in";
export const HUB_URL = "https://qmdhub.co.in/";
export const NQM_URL = "https://dst.gov.in/";
/** The About / landing page: a static page (web/public/about.html, edited by hand). Visitors who are not logged in get
 *  it at "/"; "?from=app" turns its "Log in" buttons into "Open PRAYOGA". */
export const ABOUT_PAGE = "/about.html";

/** The About text of PRAYOGA, with its links. */
export function AboutText({ inline = false }: { inline?: boolean } = {}) {
  const [released, setReleased] = useState(false);
  useEffect(() => { let on = true; fetchPublicRelease().then((v) => on && setReleased(v)); return () => { on = false; }; }, []);
  const link = (href: string, text: string) => (
    <Anchor href={href} target="_blank" rel="noopener noreferrer" size="xs" inherit>{text}</Anchor>
  );
  return (
    <Stack gap={6} mt={inline ? 0 : "auto"} pt={inline ? 0 : "md"} data-testid="about-text">
      <Expansion marked size="xs" c="dimmed" lh={1.45} />
      {/* CREDIT_LINE word for word, with the two names linked (AboutText.test checks the text) */}
      <Text size="xs" c="dimmed" lh={1.45} data-testid="credit-line">
        Supported by the {link(HUB_URL, "Quantum Materials and Devices Hub")}, {link(NQM_URL, "National Quantum Mission")},
        DST, Govt of India
      </Text>
      <Text size="xs" c="dimmed" lh={1.45}>
        Contact <Anchor href={`mailto:${SUPPORT_EMAIL}`} size="xs" inherit>{SUPPORT_EMAIL}</Anchor> for any queries / support.
      </Text>
      <Text size="xs" c="dimmed" lh={1.45} data-testid="license-text">
        {released ? <>Free software under the {link("https://www.gnu.org/licenses/agpl-3.0.html", "GNU AGPL")} ({LICENSE_SPDX}):
          every user of this server can get its source code. </>
          : <span data-testid="pre-release">{PRE_RELEASE_NOTE}. </span>}{COPYRIGHT_NOTICE}.
      </Text>
      <Group gap="xs">
        <Anchor href={`${ABOUT_PAGE}?from=app`} size="xs" fw={600} data-testid="about-link">
          About PRAYOGA
        </Anchor>
        {released && <Anchor href={SOURCE_URL} target="_blank" rel="noopener noreferrer" size="xs" fw={600} data-testid="source-link">
          Source code
        </Anchor>}
      </Group>
    </Stack>
  );
}

/** The menu's last line (19 Dec 2026): "About PRAYOGA · Support". About opens the full text (name, credit line,
 *  contact, release note or licence and source code, copyright) on a click or on hover; Support writes to the
 *  support address. The full text stays on the About page and the public pages. */
export function AboutLine() {
  const [opened, { open, close, toggle }] = useDisclosure(false);
  const timer = useRef<number | undefined>(undefined);
  const enter = () => { window.clearTimeout(timer.current); open(); };
  const leave = () => { timer.current = window.setTimeout(close, 250); };
  return (
    <Group gap={6} pt="xs" mt="auto" wrap="nowrap" data-testid="about-line"
      style={{ borderTop: "1px solid var(--mantine-color-default-border)" }}>
      <Popover opened={opened} onChange={(o) => (o ? open() : close())} position="top-start" width={300} shadow="md" withArrow>
        <Popover.Target>
          <UnstyledButton onClick={toggle} onMouseEnter={enter} onMouseLeave={leave} data-testid="about-open"
            aria-expanded={opened}>
            <Text size="xs" fw={600} c="blue">About PRAYOGA</Text>
          </UnstyledButton>
        </Popover.Target>
        <Popover.Dropdown onMouseEnter={enter} onMouseLeave={leave} data-testid="about-dropdown">
          <AboutText inline />
        </Popover.Dropdown>
      </Popover>
      <Text size="xs" c="dimmed">·</Text>
      <Anchor href={`mailto:${SUPPORT_EMAIL}`} size="xs" fw={600} data-testid="support-link">Support</Anchor>
    </Group>
  );
}

type NavItem = { to: string; label: string; color?: string; count?: number };

/** The left menu (``classes``: false on a research site - no Classes or Study): Home, one entry per module (its home page, with the user's project count), the user's work, help. */
export function navSections(projects: Project[] | undefined, admin: boolean, coordinator = false, classes = true,
                            packages = false): { title?: string; items: NavItem[] }[] {
  const count = (product: string | null) => (product && projects ? projects.filter((p) => p.product === product).length : 0);
  return [
    { items: [{ to: "/", label: "Home" }] },
    { title: "Modules", items: MODULES.map((m) => ({ to: modulePath(m.slug), label: m.name, color: m.color,
      count: count(m.product) || undefined })) },
    { title: "My work", items: [{ to: "/projects", label: "All projects", count: projects?.length || undefined },
      { to: "/jobs", label: "Jobs" }, ...(classes ? [{ to: "/classes", label: "Classes" }] : []),
      ...(packages && classes ? [{ to: "/packages", label: "Course packages" }] : []),
      ...(coordinator && classes ? [{ to: "/study", label: "Study" }] : [])] },
    { title: "Help", items: [{ to: "/manual", label: "Manual" }, { to: "/references", label: "References" },
      { to: "/account", label: "My plan & usage" },
      ...(admin ? [{ to: "/admin", label: "Admin" }] : [])] },
  ];
}

export function Layout({ children }: { children: ReactNode }) {
  const [opened, { toggle, close }] = useDisclosure();
  const { data: me } = useMe();
  const { logout, accountUrl } = useAuth();
  const { pathname } = useLocation();
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => get<Project[]>("/projects"), enabled: !!me });
  const site = useSite();
  const sections = navSections(projects.data, canAdminister(me), !!me?.is_study_coordinator || me?.role === "admin", site.classes,
    !!me?.is_teacher || canAdminister(me));
  const here = moduleOfPath(pathname, projects.data);
  // a project's page lights up its module, not "All projects"
  const active = (to: string) => (to === "/" ? pathname === "/" : to === "/projects" ? pathname === to && !here
    : pathname.startsWith(to) || (!!here && to === modulePath(here)));

  return (
    <AppShell header={{ height: 60 }} navbar={{ width: 220, breakpoint: "sm", collapsed: { mobile: !opened } }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Menu" />
            <img src="/logo.png" alt="" height={34} style={{ display: "block" }} />
            <Text fw={700} size="lg">
              PRAYOGA
            </Text>
          </Group>
          {me && (
            <Group gap="xs" wrap="nowrap">
              <Badge variant="light" visibleFrom="xs">
                {me.plan_name} plan
              </Badge>
              <Menu position="bottom-end" withinPortal>
                <Menu.Target>
                  <UnstyledButton aria-label="Account menu">
                    <Indicator disabled={!me.unread_notifications} label={me.unread_notifications} size={16}>
                      <Text size="sm" fw={500} maw={180} truncate="end">
                        {me.name || me.email}
                      </Text>
                    </Indicator>
                  </UnstyledButton>
                </Menu.Target>
                <Menu.Dropdown>
                  <Menu.Label>{me.email}</Menu.Label>
                  <Menu.Item component={RouterLink} to="/account">
                    My plan & usage
                  </Menu.Item>
                  <Menu.Item component={RouterLink} to="/account#notices">
                    Notices{me.unread_notifications ? ` (${me.unread_notifications} new)` : ""}
                  </Menu.Item>
                  {accountUrl && (
                    <Menu.Item component="a" href={accountUrl}>
                      Password and sign-in
                    </Menu.Item>
                  )}
                  <Menu.Divider />
                  <Menu.Item onClick={logout}>Log out</Menu.Item>
                </Menu.Dropdown>
              </Menu>
            </Group>
          )}
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="sm">
        <Stack gap={2} style={{ overflowY: "auto", flex: 1, minHeight: 0 }}>
          {sections.map((sec, i) => (
            <Stack gap={2} key={sec.title ?? i} data-testid={`nav-${(sec.title ?? "home").toLowerCase().replace(" ", "-")}`}>
              {sec.title && <Text size="xs" fw={700} c="dimmed" tt="uppercase" mt="sm" mb={2} px="sm" style={{ letterSpacing: "0.06em" }}>{sec.title}</Text>}
              {sec.items.map((it) => (
                <NavLink key={it.to} component={RouterLink} to={it.to} label={it.label} active={active(it.to)} onClick={close}
                  leftSection={it.color ? <span style={{ width: 9, height: 9, borderRadius: 3, background: it.color, display: "block" }} /> : undefined}
                  rightSection={it.count ? <Text size="xs" c="dimmed">{it.count}</Text> : undefined} />
              ))}
            </Stack>
          ))}
        </Stack>
        <AboutLine />
      </AppShell.Navbar>
      <AppShell.Main>
        <NewVersionBanner />
        {me?.status === "pending" && (
          <Text c="orange" mb="md" fw={500}>
            Your account is waiting for approval by an administrator. You can look around; calculations start once it is approved.
          </Text>
        )}
        {me?.examples_hidden && (pathname === "/" || pathname.startsWith("/m/")) && <ExamplesHiddenNote granted={me.examples_granted ?? []}
          reasons={me.examples_block ?? ["class"]} groupAllowed={me.examples_group_allowed} />}
        {children}
      </AppShell.Main>
    </AppShell>
  );
}

/** The module a page belongs to: /m/<slug>/..., or a project page (by the project's product). */
function moduleOfPath(pathname: string, projects: Project[] | undefined): ModuleSlug | undefined {
  const m = /^\/m\/([^/]+)/.exec(pathname);
  if (m) return m[1] as ModuleSlug;
  const p = /^\/projects\/([^/]+)/.exec(pathname);
  if (p) return moduleOfProduct(projects?.find((x) => x.id === p[1])?.product)?.slug;
  return undefined;
}

/** Why the illustrative projects (and the copies of them) are not shown: the account switch (an administrator opens
 *  it), an open class (until it closes), or both; on an education site also what the user's groups allow, with each
 *  reason that applies said (Sundeep, 18 Dec 2026). */
export function ExamplesHiddenNote({ granted, reasons = ["class"], groupAllowed = [] }:
    { granted: string[]; reasons?: string[]; groupAllowed?: string[] }) {
  const account = reasons.includes("account");
  const inClass = reasons.includes("class");
  const site = reasons.includes("site");                                // an education site (G7)
  const onlySite = site && !account && !inClass;
  let text: string;
  if (onlySite) {
    text = "On this education site, only the illustrative projects your group allows are open"
      + (granted.length ? ` (${granted.length} for you)` : " (none yet: ask your group admin)");
  } else if (site) {
    const parts = [account && "closed for your account by an administrator",
                   inClass && "hidden while you are a student in an open class"].filter(Boolean) as string[];
    const allows = groupAllowed.length ? `your group allows: these ${groupAllowed.length}`
                                       : "your group allows: none (ask your group admin)";
    text = `Illustrative projects and your copies of them are ${parts.join(", and ")}; ${allows}`
      + (granted.length ? `; ${granted.length} opened to you` : "");
  } else {
    text = (account
      ? "Illustrative projects are closed for your account: they and your copies of them are hidden until an administrator opens them"
      : "You are a student in an open class: the illustrative projects and your copies of them are hidden until the class closes")
      + (granted.length ? ` (except ${granted.length} opened to you)` : "");
  }
  return (
    <Alert color="gray" p="xs" mb="md" data-testid="examples-hidden">
      <Text size="sm">{text}.</Text>
    </Alert>
  );
}

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <Group justify="space-between" mb="md" wrap="wrap">
      <Text component="h1" fw={700} fz={24} m={0}>
        {title}
      </Text>
      <Group gap="xs">{children}</Group>
    </Group>
  );
}

