// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// The manual in the app (groups G10): /manual lists the user guides (docs/guide/*.md, bundled at build time) and
// /manual/<page> shows one, with the app's Markdown renderer - also without signing in (PUBLIC_PATHS). Links between
// guide pages stay in the app (with their #anchors); links to the repository's other docs are shown as text until
// the repository is public; the guides' images come from the app's own files (web/public).
import { Anchor, Card, Group, Loader, SimpleGrid, Stack, Text } from "@mantine/core";
import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { Markdown, type LinkResolver } from "../components/Markdown";
import { PageTitle } from "../components/Layout";

// docs/guide/*.md as text, each loaded when it is shown (the Docker build copies docs/guide beside web/)
const SOURCES = import.meta.glob("../../../docs/guide/*.md", { query: "?raw", import: "default" }) as
  Record<string, () => Promise<string>>;

/** The guide pages: slug (the file name, lower case) -> loader; in the order of MANUAL_ORDER, then the rest. */
export const MANUAL_ORDER = ["getting_started", "dft", "skfitter", "wannier", "properties", "negf", "recipes", "sharing",
  "classes", "packages", "admin", "install"];
export const MANUAL_TITLES: Record<string, string> = {
  getting_started: "Getting started", dft: "DFT (Quantum ESPRESSO)", skfitter: "Tight Binding: Slater-Koster fits (SKFitter)",
  wannier: "Tight Binding: Wannier functions", properties: "Properties", negf: "NEGF transport", recipes: "Recipes",
  sharing: "Sharing projects", classes: "Classes and assignments", packages: "Course packages", admin: "Administration",
  install: "Installing PRAYOGA",
};
/** Links under a page's card on the index: its main sections (anchors checked by Manual.test). */
export const MANUAL_SECTIONS: Record<string, [string, string][]> = {
  recipes: [["Quantum ESPRESSO", "quantum-espresso-recipe-prayoga-qe-recipe-version-1"],
    ["Wannier", "wannier-recipe-prayoga-wannier-recipe-version-1"],
    ["SKFitter", "skfitter-recipe-prayoga-skfitter-recipe-version-1"],
    ["Properties", "properties-recipe-prayoga-properties-recipe-version-1"]],
};

export const slugOfFile = (path: string) => path.replace(/^.*\//, "").replace(/\.md$/i, "").toLowerCase();

export function manualPages(): { slug: string; load: () => Promise<string> }[] {
  const all = Object.entries(SOURCES).map(([path, load]) => ({ slug: slugOfFile(path), load }));
  const rank = (s: string) => (MANUAL_ORDER.includes(s) ? MANUAL_ORDER.indexOf(s) : 100);
  return all.sort((a, b) => rank(a.slug) - rank(b.slug) || a.slug.localeCompare(b.slug));
}

/** A guide's link, seen from the manual: another guide page (and anchor) in the app; an anchor on this page; an
 *  outside address as it is; the repository's other docs (../X.md) as text. */
export function manualLink(page: string, known: string[]): LinkResolver {
  return (href) => {
    if (/^(https?:|mailto:)/.test(href)) return { to: href };
    if (href.startsWith("#")) return { to: `/manual/${page}${href}`, internal: true };
    const m = /^([A-Za-z0-9_-]+)\.md(#.*)?$/.exec(href);
    if (m && known.includes(m[1].toLowerCase())) return { to: `/manual/${m[1].toLowerCase()}${m[2] ?? ""}`, internal: true };
    return null;
  };
}

/** A guide's image: the app's own files (../../web/public/x -> /x); anything else is left out. */
export const manualImage = (src: string) => (src.startsWith("../../web/public/") ? src.slice("../../web/public".length) : null);

/** The guide's title (its first "# " heading), without the heading in the text. */
export function splitTitle(text: string): [string, string] {
  const m = /^#\s+(.+)\n/.exec(text.replace(/\r\n?/g, "\n"));
  return m ? [m[1].trim(), text.replace(/\r\n?/g, "\n").slice(m[0].length)] : ["", text];
}

export function Manual() {
  const { page } = useParams();
  const { hash } = useLocation();
  const pages = manualPages();
  const known = pages.map((p) => p.slug);
  const [text, setText] = useState<string | null>(null);
  const current = page ? pages.find((p) => p.slug === page.toLowerCase()) : undefined;
  useEffect(() => {
    let on = true;
    setText(null);
    current?.load().then((t) => on && setText(t));
    return () => { on = false; };
  }, [current?.slug]);                                       // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                          // the #anchor, once the page is there
    if (text && hash) document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView();
  }, [text, hash]);
  if (!page) {
    return (
      <Stack data-testid="manual-index">
        <PageTitle title="Manual" />
        <Text size="sm" c="dimmed">The user guides of PRAYOGA. The module pages and the illustrative projects' guides
          explain each calculation where you run it.</Text>
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
          {pages.map((p) => (
            <Card key={p.slug} withBorder data-testid={`manual-card-${p.slug}`}>
              <Anchor component={Link} to={`/manual/${p.slug}`} fw={600} c="inherit">{MANUAL_TITLES[p.slug] ?? p.slug}</Anchor>
              {MANUAL_SECTIONS[p.slug] && <Group gap={8} mt={4}>{MANUAL_SECTIONS[p.slug].map(([label, anchor]) => (
                <Anchor key={anchor} component={Link} to={`/manual/${p.slug}#${anchor}`} size="xs"
                  data-testid={`manual-section-${anchor}`}>{label}</Anchor>))}</Group>}
            </Card>))}
        </SimpleGrid>
      </Stack>
    );
  }
  if (!current) {
    return <Stack><PageTitle title="Manual" /><Text size="sm" data-testid="manual-missing">No such page.{" "}
      <Anchor component={Link} to="/manual">All pages</Anchor></Text></Stack>;
  }
  if (text === null) return <Loader size="sm" />;
  const [title, body] = splitTitle(text);
  return (
    <Stack gap="xs" data-testid="manual-page">
      <Group gap={6}><Anchor component={Link} to="/manual" size="sm">Manual</Anchor><Text size="sm" c="dimmed">/</Text>
        <Text size="sm">{MANUAL_TITLES[current.slug] ?? title}</Text></Group>
      <PageTitle title={title || current.slug} />
      <Markdown source={body} ids resolve={manualLink(current.slug, known)} image={manualImage} testId="manual-text" />
    </Stack>
  );
}
