// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// A small Markdown renderer for the guides of the illustrative projects (examples/skfitter/<id>/GUIDE.md):
// headings (#, ##, ###), paragraphs, bullet (* / -) and numbered lists, tables (| a | b |), block quotes (>), and
// inline **bold**, *italic*, `code` and [links](url). Everything is rendered as React elements (no raw HTML).
// With ``math`` (questions and answers of assignments, classes A7) also $inline$ and $$display$$ LaTeX, typeset by
// KaTeX (trust off).
// For the in-app manual (docs/guide, groups G10) also fenced code blocks, rules (---), HTML comments (left out),
// nested list items, <img> lines, heading ids (#anchors as GitHub makes them) and links resolved by the page.
import { Anchor, Blockquote, Code, Divider, List, Table, Text, Title } from "@mantine/core";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { loadKatex, renderFormula } from "./Formula";

/** Inline LaTeX: the source until KaTeX has loaded. */
export function InlineMath({ tex, display = false }: { tex: string; display?: boolean }) {
  const [html, setHtml] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    loadKatex().then((k) => { if (alive) setHtml(renderFormula(k, tex, display)); }).catch(() => undefined);
    return () => { alive = false; };
  }, [tex, display]);
  const style = display ? { display: "block", overflowX: "auto" as const } : undefined;
  return html ? <span title={tex} style={style} data-math={tex} dangerouslySetInnerHTML={{ __html: html }} />
    : <Code style={style} data-math={tex}>{tex}</Code>;
}

type Block =
  | { kind: "h"; level: number; text: string }
  | { kind: "p"; text: string }
  | { kind: "ul" | "ol"; items: string[]; depths?: number[] }
  | { kind: "table"; head: string[]; rows: string[][] }
  | { kind: "quote"; text: string }
  | { kind: "code"; lang: string; text: string }
  | { kind: "hr" }
  | { kind: "img"; src: string; alt: string; height?: number; caption: string };

/** A heading's anchor, as GitHub makes it: lower case, punctuation out, spaces to "-". */
export function slugOf(text: string): string {
  return text.toLowerCase().replace(/<[^>]+>/g, "").replace(/[^\p{L}\p{N}\s_-]/gu, "")
    .trim().replace(/\s/g, "-");
}

/** Where a link goes: an address for the app (internal: a route), an outside address, or null (shown as text). */
export type LinkResolver = (href: string) => { to: string; internal?: boolean } | null;

const cells = (line: string) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

export function parseMarkdown(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const out: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (/^\s*<!--/.test(line)) {                                   // an HTML comment: left out
      while (i < lines.length && !lines[i].includes("-->")) i++;
      i++;
      continue;
    }
    const fence = /^\s*```(\S*)/.exec(line);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) body.push(lines[i++]);
      i++;
      out.push({ kind: "code", lang: fence[1], text: body.join("\n") });
      continue;
    }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { out.push({ kind: "hr" }); i++; continue; }
    const img = /^\s*<img\s([^>]*)>(.*)$/.exec(line);
    if (img) {
      const attr = (n: string) => new RegExp(`${n}="([^"]*)"`).exec(img[1])?.[1];
      out.push({ kind: "img", src: attr("src") ?? "", alt: attr("alt") ?? "", height: Number(attr("height")) || undefined,
        caption: img[2].trim() });
      i++;
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) { out.push({ kind: "h", level: h[1].length, text: h[2].trim() }); i++; continue; }
    if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = cells(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
      out.push({ kind: "table", head, rows });
      continue;
    }
    const bullet = /^\s*[*-]\s+/;
    const number = /^\s*\d+[.)]\s+/;
    if (bullet.test(line) || number.test(line)) {
      const re = bullet.test(line) ? bullet : number;
      const items: string[] = [];
      const depths: number[] = [];
      const indent = (l: string) => /^\s*/.exec(l)![0].length;
      const base = indent(line);
      while (i < lines.length && lines[i].trim()) {
        const l = lines[i];
        if ((re.test(l) || bullet.test(l) || number.test(l)) && indent(l) > base + 1 && items.length) {
          items.push(l.replace(bullet.test(l) ? bullet : number, ""));       // a nested item
          depths.push(1);
        } else if (re.test(l) && indent(l) <= base + 1) {
          items.push(l.replace(re, ""));
          depths.push(0);
        } else if (/^\s+/.test(l) && items.length) items[items.length - 1] += " " + l.trim();
        else break;
        i++;
      }
      out.push({ kind: re === bullet ? "ul" : "ol", items, ...(depths.some((d) => d) ? { depths } : {}) });
      continue;
    }
    if (/^\s*>/.test(line)) {
      const parts: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) parts.push(lines[i++].replace(/^\s*>\s?/, ""));
      out.push({ kind: "quote", text: parts.join(" ") });
      continue;
    }
    const parts: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4})\s/.test(lines[i]) && !/^\s*\|/.test(lines[i])
      && !bullet.test(lines[i]) && !number.test(lines[i]) && !/^\s*>/.test(lines[i]) && !/^\s*```/.test(lines[i])
      && !/^\s*<!--/.test(lines[i])) parts.push(lines[i++].trim());
    out.push({ kind: "p", text: parts.join(" ") });
  }
  return out;
}

/** Inline markup: `code`, **bold**, *italic*, [text](url); with ``math`` also $...$ and $$...$$. */
export function inline(text: string, key = "i", math = false, resolve?: LinkResolver): ReactNode[] {
  const out: ReactNode[] = [];
  const re = math
    ? /(\$\$[^$]+\$\$|\$[^$\n]+\$)|(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[[^\]]+\]\([^)\s]+\))/g
    : /()(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[[^\]]+\]\([^)\s]+\))/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let n = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    const k = `${key}-${n++}`;
    if (m[1]) out.push(t.startsWith("$$") ? <InlineMath key={k} tex={t.slice(2, -2)} display /> : <InlineMath key={k} tex={t.slice(1, -1)} />);
    else if (m[2]) out.push(<Code key={k}>{t.slice(1, -1)}</Code>);
    else if (m[3]) out.push(<strong key={k}>{inline(t.slice(2, -2), k, math, resolve)}</strong>);
    else if (m[4]) out.push(<em key={k}>{inline(t.slice(1, -1), k, math, resolve)}</em>);
    else {
      const [, label, href] = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(t)!;
      const r = resolve ? resolve(href) : null;
      const safe = r ? r.to : !resolve && /^(https?:|mailto:|\/)/.test(href) ? href : undefined;
      const text = inline(label, k, math, resolve);
      if (r?.internal) out.push(<Anchor key={k} component={Link} to={r.to} inherit>{text}</Anchor>);
      else out.push(safe ? <Anchor key={k} inherit href={safe} target={safe.startsWith("/") || safe.startsWith("#") ? undefined : "_blank"}
        rel="noreferrer">{text}</Anchor> : <span key={k}>{text}</span>);
    }
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ source, math = false, testId, resolve, ids = false, image }: { source: string; math?: boolean;
    testId?: string; resolve?: LinkResolver; ids?: boolean; image?: (src: string) => string | null }) {
  const inline_ = (t: string, k: string) => inline(t, k, math, resolve);
  const list = (items: string[], depths: number[] | undefined, ordered: boolean, k: string) => {
    const groups: { text: string; sub: string[] }[] = [];
    items.forEach((it, j) => (depths?.[j] && groups.length ? groups[groups.length - 1].sub.push(it) : groups.push({ text: it, sub: [] })));
    return (
      <List key={k} type={ordered ? "ordered" : "unordered"} size="sm" spacing={2} mb="xs" withPadding>
        {groups.map((g, j) => <List.Item key={j}>{inline_(g.text, `${k}-${j}`)}
          {!!g.sub.length && <List size="sm" spacing={2} withPadding>{g.sub.map((x, l) =>
            <List.Item key={l}>{inline_(x, `${k}-${j}-${l}`)}</List.Item>)}</List>}</List.Item>)}
      </List>
    );
  };
  return (
    <div className="prayoga-markdown" data-testid={testId}>
      {parseMarkdown(source).map((b, i) => {
        const k = `b${i}`;
        switch (b.kind) {
          case "h":
            return <Title key={k} order={Math.min(6, b.level + 1) as 2 | 3 | 4 | 5} mt={i ? "md" : 0} mb={4}
              id={ids ? slugOf(b.text) : undefined}>{inline_(b.text, k)}</Title>;
          case "code":
            return <Code key={k} block mb="xs" data-lang={b.lang || undefined}>{b.text}</Code>;
          case "hr":
            return <Divider key={k} my="md" />;
          case "img": {
            const src = image ? image(b.src) : null;
            return (
              <Text key={k} size="xs" c="dimmed" mb="xs" component="div">
                {src && <img src={src} alt={b.alt} height={b.height} style={{ verticalAlign: "middle", marginRight: 8 }} />}
                {inline_(b.caption, k)}
              </Text>);
          }
          case "p":
            return <Text key={k} size="sm" mb="xs">{inline_(b.text, k)}</Text>;
          case "ul":
          case "ol":
            return list(b.items, b.depths, b.kind === "ol", k);
          case "table":
            return (
              <Table.ScrollContainer key={k} minWidth={400} mb="sm">
                <Table striped withTableBorder fz="sm" verticalSpacing={4}>
                  <Table.Thead><Table.Tr>{b.head.map((c, j) => <Table.Th key={j}>{inline_(c, `${k}-h${j}`)}</Table.Th>)}</Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {b.rows.map((r, j) => (
                      <Table.Tr key={j}>{r.map((c, l) => <Table.Td key={l}>{inline_(c, `${k}-${j}-${l}`)}</Table.Td>)}</Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            );
          case "quote":
            return <Blockquote key={k} p="sm" mb="xs" fz="sm">{inline_(b.text, k)}</Blockquote>;
        }
      })}
    </div>
  );
}
