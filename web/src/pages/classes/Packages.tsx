// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Course packages (groups G9c; docs/guide/PACKAGES.md): the libraries the user reads (their own, their groups', the
// site's) with their packages - add (upload) where allowed, download, delete; and, on a class, "From a package…":
// use a library's package in the class, or import a file and use it in one step. Assignments arrive as drafts.
import { Alert, Anchor, Badge, Button, Card, Checkbox, FileInput, Group, Modal, Select, Stack, Table, Text, TextInput } from "@mantine/core";
import { NUMBERS_INVALID, NumberField, useNumbersValid } from "../../components/NumberField";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { ErrorBox, notifyError, notifyOk } from "../../components/Errors";
import { PageTitle } from "../../components/Layout";
import { del, download, downloadPost, formatDate, get, post, postFile, type AssignmentInfo, type ClassInfo } from "../../lib/api";
import { libraryId, libraryQuery, packageFileName, PACKAGE_SUFFIX, type PackageInfo, type PackagesView } from "../../lib/packages";

/** Where an assignment came from (teacher, TAs): the package and version, and "vN available" when a library has a
 *  later one (the assignment never changes by itself: use the new version for new drafts). */
export function PackageLine({ p }: { p: NonNullable<AssignmentInfo["package"]> }) {
  return (
    <Group gap={6} data-testid="assignment-package">
      <Text size="xs" c="dimmed">From the course package {p.key} v{p.version}{p.library ? ` (${p.library})` : ""}</Text>
      {p.newer && <Badge size="xs" color="orange" variant="light" data-testid="package-newer"
        title={`${p.newer.title}: use it from the class's Assignments tab for new drafts; this assignment stays as it is`}>
        v{p.newer.version} available</Badge>}
    </Group>
  );
}

const usePackages = () => useQuery({ queryKey: ["packages"], queryFn: () => get<PackagesView>("/packages") });

function PackageRow({ p, onDelete }: { p: PackageInfo; onDelete?: () => void }) {
  return (
    <Table.Tr data-testid={`package-${p.key}-${p.version}`}>
      <Table.Td><Text size="sm" fw={600}>{p.title}</Text>
        <Text size="xs" c="dimmed">{p.key} · {p.author} · {p.licence}</Text></Table.Td>
      <Table.Td><Badge variant="light" size="sm">v{p.version}</Badge></Table.Td>
      <Table.Td><Text size="xs">{p.assignments.length} assignment{p.assignments.length === 1 ? "" : "s"}:{" "}
        {p.assignments.map((a) => a.title).join(", ")}</Text></Table.Td>
      <Table.Td><Text size="xs" c="dimmed">{p.uploaded_by ?? ""}, {formatDate(p.uploaded_at)}</Text></Table.Td>
      <Table.Td>
        <Group gap={4} wrap="nowrap">
          <Button size="compact-xs" variant="subtle" data-testid={`package-download-${p.id}`}
            onClick={() => download(`/packages/${p.id}/file`, packageFileName(p)).catch(notifyError)}>Download</Button>
          {p.can_delete && onDelete && <Button size="compact-xs" variant="subtle" color="red" onClick={onDelete}
            data-testid={`package-delete-${p.id}`}>Delete</Button>}
        </Group>
      </Table.Td>
    </Table.Tr>
  );
}

/** /packages: every library the user reads, with its packages; add a package where allowed. */
export function Packages() {
  const q = usePackages();
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [deleting, setDeleting] = useState<PackageInfo | null>(null);
  const remove = useMutation({
    mutationFn: (p: PackageInfo) => del(`/packages/${p.id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["packages"] }); setDeleting(null); notifyOk("Deleted from the library."); },
    onError: (e) => notifyError(e) });
  if (q.error) return <ErrorBox error={q.error} />;
  if (!q.data) return null;
  const { libraries, packages } = q.data;
  const canAdd = libraries.some((l) => l.can_add);
  return (
    <Stack>
      <PageTitle title="Course packages">
        {canAdd && <Button onClick={() => setAdding(true)} data-testid="package-add">Add a package…</Button>}
      </PageTitle>
      <Text size="sm" c="dimmed">A course package holds a course's assignments, questions (with marking guides) and
        starting projects. Use one in a class from the class's Assignments tab: the assignments arrive as drafts.</Text>
      {libraries.map((l) => {
        const mine = packages.filter((p) => libraryId(p) === libraryId(l));
        return (
          <Card withBorder key={libraryId(l)} data-testid={`library-${libraryId(l)}`}>
            <Text fw={600} size="sm" mb="xs">{l.name}</Text>
            {!mine.length ? <Text size="sm" c="dimmed">No packages yet.</Text> : (
              <Table fz="sm">
                <Table.Tbody>{mine.map((p) => <PackageRow key={p.id} p={p} onDelete={() => setDeleting(p)} />)}</Table.Tbody>
              </Table>)}
          </Card>);
      })}
      {adding && <AddPackageModal libraries={libraries.filter((l) => l.can_add).map((l) => ({ value: libraryId(l), label: l.name }))}
        onClose={() => setAdding(false)} />}
      {deleting && (
        <Modal opened onClose={() => setDeleting(null)} title="Delete from the library" centered>
          <Stack>
            <Text size="sm">Delete {deleting.title} v{deleting.version} from the library? Assignments made from it keep
              everything (they are copies).</Text>
            <Group justify="flex-end">
              <Button variant="default" onClick={() => setDeleting(null)}>Cancel</Button>
              <Button color="red" loading={remove.isPending} onClick={() => remove.mutate(deleting)}
                data-testid="package-delete-confirm">Delete</Button>
            </Group>
          </Stack>
        </Modal>)}
    </Stack>
  );
}

function AddPackageModal({ libraries, onClose }: { libraries: { value: string; label: string }[]; onClose: () => void }) {
  const qc = useQueryClient();
  const [lib, setLib] = useState<string | null>(libraries[0]?.value ?? null);
  const [file, setFile] = useState<File | null>(null);
  const add = useMutation({
    mutationFn: () => postFile<PackageInfo>(`/packages?${libraryQuery(lib!)}`, file!),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["packages"] }); notifyOk(`${p.title} v${p.version} added.`); onClose(); },
  });
  return (
    <Modal opened onClose={onClose} title="Add a package" centered>
      <Stack>
        <Select label="Library" value={lib} onChange={setLib} data={libraries} data-testid="package-library" />
        <FileInput label="Package file" placeholder={`…${PACKAGE_SUFFIX}`} value={file} onChange={setFile}
          accept={`${PACKAGE_SUFFIX},.zip`} data-testid="package-file" />
        <ErrorBox error={add.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button onClick={() => add.mutate()} loading={add.isPending} disabled={!lib || !file} data-testid="package-add-save">Add</Button>
        </Group>
      </Stack>
    </Modal>
  );
}

/** On a class (teacher): a library's package (all or some of its assignments), or a file straight from the computer
 *  ("Import and use in class"), as draft assignments. */
export function UsePackageModal({ classId, onClose }: { classId: string; onClose: () => void }) {
  const q = usePackages();
  const qc = useQueryClient();
  const [pid, setPid] = useState<string | null>(null);
  const [items, setItems] = useState<string[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const done = (made: AssignmentInfo[]) => {
    qc.invalidateQueries({ queryKey: ["class", classId] });
    notifyOk(`${made.length} draft assignment${made.length === 1 ? "" : "s"} added: check them, then open them.`);
    onClose();
  };
  const use = useMutation({ mutationFn: () => post<AssignmentInfo[]>(`/classes/${classId}/packages/${pid}/use`, { items }),
    onSuccess: done });
  const imp = useMutation({ mutationFn: () => postFile<AssignmentInfo[]>(`/classes/${classId}/packages/import`, file!),
    onSuccess: done });
  const packages = q.data?.packages ?? [];
  const names = Object.fromEntries((q.data?.libraries ?? []).map((l) => [libraryId(l), l.name]));
  const chosen = packages.find((p) => p.id === pid);
  return (
    <Modal opened onClose={onClose} title="Assignments from a course package" centered size="lg">
      <Stack>
        <ErrorBox error={q.error} />
        {q.data && !packages.length && <Text size="sm" c="dimmed" data-testid="packages-none">No packages in your
          libraries yet: import a file below, or add one under <Anchor component={Link} to="/packages">Course packages</Anchor>.</Text>}
        {!!packages.length && <>
          <Select label="Package" searchable value={pid} onChange={(v) => { setPid(v); setItems([]); }} data-testid="use-package"
            data={packages.map((p) => ({ value: p.id, label: `${p.title} · ${p.key} v${p.version} (${names[libraryId(p)] ?? p.library})` }))} />
          {chosen && (
            <Checkbox.Group label="Assignments (none ticked: all)" value={items} onChange={setItems}>
              <Stack gap={4} mt={4}>{chosen.assignments.map((a) => (
                <Checkbox key={a.key} value={a.key} data-testid={`use-item-${a.key}`}
                  label={`${a.title} · ${a.questions} question${a.questions === 1 ? "" : "s"}${a.marks ? ` · ${a.marks} marks` : ""}`
                    + (a.start?.example ? ` · starts from ${a.start.example}` : "")} />))}</Stack>
            </Checkbox.Group>)}
          <ErrorBox error={use.error} />
          <Group justify="flex-end"><Button onClick={() => use.mutate()} loading={use.isPending} disabled={!pid}
            data-testid="use-package-save">Use in my class</Button></Group>
        </>}
        <Card withBorder>
          <Text size="sm" fw={600} mb={4}>Import a file and use it</Text>
          <Text size="xs" c="dimmed" mb="xs">The package goes into your library, then all its assignments into this class.</Text>
          <Group align="flex-end">
            <FileInput placeholder={`…${PACKAGE_SUFFIX}`} value={file} onChange={setFile} accept={`${PACKAGE_SUFFIX},.zip`}
              data-testid="import-package-file" style={{ flex: 1 }} />
            <Button onClick={() => imp.mutate()} loading={imp.isPending} disabled={!file} data-testid="import-package-save">
              Import and use in class</Button>
          </Group>
          <ErrorBox error={imp.error} />
        </Card>
        <Alert color="gray" p="xs"><Text size="xs">Each assignment arrives as a draft with its questions, marking guides and
          a starting project of your own (within your plan). Nothing reaches students until you open it.</Text></Alert>
      </Stack>
    </Modal>
  );
}

/** A package key from a title: "Nanoelectronics (Spring 2027)" -> "nanoelectronics-spring-2027". */
export const keyOf = (title: string) => title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64) || "course";

/** "Export as course package…" (the teacher): the class's assignments (all or those ticked, in the class's order) as
 *  a package - the command line's export - downloaded and / or added to libraries the teacher may add to. */
export function ExportPackageModal({ k, onClose }: { k: ClassInfo; onClose: () => void }) {
  const numbersOk = useNumbersValid();
  const q = usePackages();
  const qc = useQueryClient();
  const list = k.assignments ?? [];
  const [ids, setIds] = useState<string[]>(list.map((a) => a.id));
  const [key, setKey] = useState(keyOf(k.title));
  const [version, setVersion] = useState<number | string>(1);
  const [title, setTitle] = useState(k.title);
  const [author, setAuthor] = useState("");
  const [licence, setLicence] = useState("All rights reserved");
  const [get_, setGet] = useState(true);
  const [libs, setLibs] = useState<string[]>([]);
  const addable = (q.data?.libraries ?? []).filter((l) => l.can_add);
  const keyOk = /^[a-z0-9][a-z0-9-]{0,63}$/.test(key);
  const body = { assignment_ids: list.filter((a) => ids.includes(a.id)).map((a) => a.id), key, version: Number(version) || 1,
    title, author, licence, libraries: libs };
  const go = useMutation({
    mutationFn: async () => {
      if (get_) await downloadPost(`/classes/${k.id}/packages/export`, { ...body, download: true },
        packageFileName({ key, version: Number(version) || 1 }));
      else await post(`/classes/${k.id}/packages/export`, body);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["packages"] });
      notifyOk([get_ && "Downloaded", libs.length && `added to ${libs.length === 1 ? "the library" : `${libs.length} libraries`}`]
        .filter(Boolean).join(" and ") + ".");
      onClose();
    },
  });
  return (
    <Modal opened onClose={onClose} title="Export as course package" centered size="lg">
      <Stack>
        <Checkbox.Group label="Assignments (with their questions, marking guides and starting projects)" value={ids} onChange={setIds}>
          <Stack gap={4} mt={4}>{list.map((a) => <Checkbox key={a.id} value={a.id} label={a.title}
            data-testid={`export-item-${a.id}`} />)}</Stack>
        </Checkbox.Group>
        <Group grow align="flex-start">
          <TextInput label="Key" value={key} onChange={(e) => setKey(e.currentTarget.value)} data-testid="export-key"
            error={keyOk ? undefined : "a-z, 0-9 and -"} description="names the package with its version" />
          <NumberField label="Version" min={1} value={version} onChange={setVersion} data-testid="export-version" />
        </Group>
        <TextInput label="Title" value={title} onChange={(e) => setTitle(e.currentTarget.value)} data-testid="export-title" />
        <Group grow>
          <TextInput label="Author" placeholder="you" value={author} onChange={(e) => setAuthor(e.currentTarget.value)} />
          <TextInput label="Licence" value={licence} onChange={(e) => setLicence(e.currentTarget.value)} data-testid="export-licence" />
        </Group>
        <Checkbox label="Download the file" checked={get_} onChange={(e) => setGet(e.currentTarget.checked)} data-testid="export-download" />
        {!!addable.length && <Checkbox.Group label="Add to" value={libs} onChange={setLibs}>
          <Group mt={4}>{addable.map((l) => <Checkbox key={libraryId(l)} value={libraryId(l)} label={l.name}
            data-testid={`export-to-${libraryId(l)}`} />)}</Group>
        </Checkbox.Group>}
        <ErrorBox error={go.error} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Cancel</Button>
          <Button title={numbersOk ? undefined : NUMBERS_INVALID} onClick={() => go.mutate()} loading={go.isPending} data-testid="export-save"
            disabled={!ids.length || !keyOk || !title.trim() || !licence.trim() || (!get_ && !libs.length) || !numbersOk}>Export</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
