// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 Indian Institute of Technology Bombay
// References: the papers the modules' methods come from, numbered per module. The same numbers appear next to what they
// are the source for (the fit set-up and the export of Slater-Koster fits, the Wannier steps).
import { Anchor, Card, Loader, Stack, Table, Text, Title } from "@mantine/core";
import { ErrorBox } from "../components/Errors";
import { PageTitle } from "../components/Layout";
import { useReferences } from "../lib/references";

/** ``publicPage``: shown without signing in (/references from the about page: "Acknowledgements & references"), with
 * the same content as the page in the app. */
export function ReferencesPage({ publicPage = false }: { publicPage?: boolean }) {
  const q = useReferences(publicPage);
  return (
    <Stack>
      <PageTitle title={publicPage ? "Acknowledgements & references" : "References"} />
      <Text c="dimmed" size="sm">
        {publicPage
          ? <>PRAYOGA builds on the codes and papers below: the papers each module's methods are based on, numbered per
              module, and the software it runs or includes with its licence. Please cite them along with PRAYOGA.</>
          : <>The papers the methods are based on, numbered per module. The numbers match the markers next to the methods
              in the modules' pages.</>}
      </Text>
      {q.isLoading && <Loader size="sm" />}
      <ErrorBox error={q.error} />
      {q.data?.map((s) => (
        <Card withBorder key={s.key} id={`refs-${s.key}`} data-testid={`references-${s.key}`}>
          <Title order={4} mb="sm">{s.program}</Title>
          {s.references.length === 0 && <Text size="sm" c="dimmed">No references yet.</Text>}
          <Stack gap="sm" component="ol" style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {s.references.map((r) => (
              <li key={r.key} id={`ref-${s.key}-${r.number}`} data-testid="reference">
                <Text size="sm">
                  <Text span fw={600}>[{r.number}]</Text> {r.citation}
                  {r.url && <>{" "}<Anchor href={r.url} target="_blank" rel="noopener noreferrer" size="sm">{r.url}</Anchor></>}
                </Text>
                {!!r.used_for?.length && <Text size="xs" c="dimmed">Used for: {r.used_for.join(", ")}</Text>}
              </li>
            ))}
          </Stack>
        </Card>
      ))}
      <SoftwareLicences />
    </Stack>
  );
}

/** The third-party software PRAYOGA runs or includes and its licences (docs/LICENSES.md, "Results"): the place the
 * about page points to before the public release, when the source code and its THIRD_PARTY_NOTICES are not public. */
export const SOFTWARE: [string, string, string][] = [
  ["Quantum ESPRESSO 7.5", "GPL-2.0-only", "DFT runs (a separate program on the server)"],
  ["Wannier90 3.1.0", "GPL-2.0-only", "Wannier functions (a separate program on the server)"],
  ["libxc 6.2.2", "MPL-2.0", "exchange-correlation functionals for Quantum ESPRESSO"],
  ["WannierBerri", "GPL-2.0-only", "Berry-phase properties from Wannier models (a separate program on the server)"],
  ["SKFitter 1.1.5", "AGPL-3.0-or-later", "Slater-Koster fits"],
  ["Kwant 1.5", "BSD-2-Clause", "NEGF device transport"],
  ["MUMPS, SCOTCH, METIS", "CeCILL-C, CeCILL-C, Apache-2.0", "Kwant's sparse solver"],
  ["pymatgen, ase", "MIT, LGPL-2.1-or-later", "crystal structures"],
  ["spglib, h5py, NumPy, SciPy", "BSD-3-Clause", "symmetry, data files, numerics"],
  ["Matplotlib", "PSF-based (Matplotlib licence)", "figures"],
  ["FastAPI, Celery, SQLAlchemy and the other server packages", "MIT / BSD / Apache-2.0 / PSF", "the server"],
  ["React, Mantine, Plotly and the other web packages", "MIT (most), Apache-2.0, BSD-3-Clause, ISC, 0BSD", "the web app"],
  ["PostgreSQL, Keycloak, Valkey, Caddy", "PostgreSQL licence, Apache-2.0, BSD-3-Clause, Apache-2.0", "database, sign-in, queue, web server"],
  ["Cinzel (logo wordmark)", "SIL OFL 1.1", "the logo"],
];

function SoftwareLicences() {
  return (
    <Card withBorder id="software-licences" data-testid="software-licences">
      <Title order={4} mb="xs">Software and licences</Title>
      <Text size="sm" c="dimmed" mb="xs">Third-party components keep their own licences. PRAYOGA runs the GPL programs as
        separate programs on the server.</Text>
      <Table fz="sm">
        <Table.Thead><Table.Tr><Table.Th>Software</Table.Th><Table.Th>Licence</Table.Th><Table.Th>Used for</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>{SOFTWARE.map(([n, l, u]) => (
          <Table.Tr key={n}><Table.Td>{n}</Table.Td><Table.Td>{l}</Table.Td><Table.Td>{u}</Table.Td></Table.Tr>))}</Table.Tbody>
      </Table>
    </Card>
  );
}
