// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// Admin -> Studies (14 Dec 2026, after the stack test of 0019): every research study with its institution, approval
// number, validity (valid / paused / expired / no approval yet), PI, classes with their arms, coordinators, consents
// given / withdrawn and documents; per study: Open (the full study: coordinators, documents, wording), Add a document,
// Export, Pause / Resume. The words wrap and the actions are stacked, so a laptop screen shows every column.
import { Anchor, Badge, Button, Stack, Table, Text } from "@mantine/core";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { ErrorBox, notifyError } from "../../components/Errors";
import { download, post } from "../../lib/api";
import { DocumentModal, STUDY_STATE, useStudies, type StudyInfo } from "../classes/Study";

/** ``full``: a site admin; a group admin (G5) sees their groups' studies and pauses them, without documents or export. */
export function StudiesTab({ full = true }: { full?: boolean }) {
  const qc = useQueryClient();
  const q = useStudies();
  const [adding, setAdding] = useState<StudyInfo | null>(null);
  const pause = useMutation({ mutationFn: ({ id, paused }: { id: string; paused: boolean }) => post(`/study/studies/${id}/pause`, { paused }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["studies"] }), onError: (e) => notifyError(e) });
  return (
    <Stack gap="xs" pt="md">
      <Text size="sm" c="dimmed">Every research study. Classes run without one until it is switched on in the class (Classes →
        Research study). New studies, coordinators and the wording: <Anchor component={Link} to="/study" size="sm">Study</Anchor>.</Text>
      <ErrorBox error={q.error} />
      {q.data && !q.data.length && <Text size="sm" c="dimmed">No studies yet.</Text>}
      {!!q.data?.length && (
        <Table striped fz="xs" verticalSpacing={6} data-testid="admin-studies">
          <Table.Thead><Table.Tr><Table.Th>Study</Table.Th><Table.Th>Institution</Table.Th><Table.Th>Approval</Table.Th>
            <Table.Th>Validity</Table.Th><Table.Th>PI</Table.Th><Table.Th>Classes (arm)</Table.Th><Table.Th>Coordinators</Table.Th>
            <Table.Th>Consents</Table.Th><Table.Th>Documents</Table.Th><Table.Th /></Table.Tr></Table.Thead>
          <Table.Tbody>
            {q.data.map((st) => {
              const s = STUDY_STATE[st.status];
              const coords = [...new Set([...st.coordinators, ...st.classes.flatMap((c) => c.coordinators)].map((c) => c.name))];
              const docs = st.documents.filter((d) => !d.withdrawn_at).length;
              return (
                <Table.Tr key={st.id} data-testid={`admin-study-${st.id}`} style={{ verticalAlign: "top" }}>
                  <Table.Td><Anchor component={Link} to={`/study/s/${st.id}`} fz="xs" fw={600}>{st.title}</Anchor>
                    {st.legacy && <Badge size="xs" ml={4} color="gray" variant="light">from before 0019</Badge>}</Table.Td>
                  <Table.Td>{st.approval?.institution || "-"}</Table.Td>
                  <Table.Td>{st.approval ? `${st.approval.approval_number} (${st.approval.committee})` : "-"}</Table.Td>
                  <Table.Td style={{ minWidth: 90 }}><Text size="xs" fw={600} c={s.color} data-testid={`admin-study-state-${st.id}`}>{s.label[0].toUpperCase() + s.label.slice(1)}</Text>
                    {st.approval && <Text size="xs" c="dimmed">{st.approval.valid_from} to {st.approval.valid_until}</Text>}</Table.Td>
                  <Table.Td>{st.approval?.pi || "-"}</Table.Td>
                  <Table.Td>{st.classes.map((c) => `${c.title} (${c.arm || "no arm"}${c.on ? ", on" : ""})`).join("; ") || "-"}</Table.Td>
                  <Table.Td>{coords.join(", ") || "-"}</Table.Td>
                  <Table.Td>{st.consents.given} given, {st.consents.withdrawn} withdrawn</Table.Td>
                  <Table.Td>{docs}{st.documents.length > docs ? ` (+${st.documents.length - docs} withdrawn)` : ""}</Table.Td>
                  <Table.Td><Stack gap={2} align="flex-start">
                    <Button size="compact-xs" variant="subtle" component={Link} to={`/study/s/${st.id}`}>Open</Button>
                    {full && <Button size="compact-xs" variant="subtle" onClick={() => setAdding(st)} data-testid={`admin-study-doc-${st.id}`}>Add document…</Button>}
                    {full && <Button size="compact-xs" variant="subtle" disabled={st.status !== "valid"}
                      onClick={() => download(`/study/studies/${st.id}/export.zip`, "study_export.zip").catch(notifyError)}>Export</Button>}
                    <Button size="compact-xs" variant="subtle" color={st.status === "paused" ? "teal" : "orange"} data-testid={`admin-study-pause-${st.id}`}
                      onClick={() => pause.mutate({ id: st.id, paused: st.status !== "paused" })}>{st.status === "paused" ? "Resume" : "Pause"}</Button>
                  </Stack></Table.Td>
                </Table.Tr>
              );
            })}
          </Table.Tbody>
        </Table>
      )}
      {adding && <DocumentModal st={adding} close={() => setAdding(null)} done={() => qc.invalidateQueries({ queryKey: ["studies"] })} />}
    </Stack>
  );
}
