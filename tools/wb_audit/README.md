# tools/wb_audit

Read-only audits of a PRAYOGA server, run with the server's own Python inside its API container. The image does not
contain `tools/`, so the script is copied into the container first. None needs server code of a particular version
(plain SQL; the database from `prayoga_server.db`, else from the server package of the old name, else the database
URL in the environment), so they also run on a server from before the rename. Nothing is written: one read-only
transaction, rolled back. Users are named by id only (no e-mail: the output may be copied into reports).

| Script | Lists | Options |
| --- | --- | --- |
| `kt0_uneven_grids.py` | Properties AHC / SHC jobs on the WannierBerri engine that ran at kT = 0 on an uneven Fermi-energy grid (values on the wrong energies; docs/PROPERTIES.md, "kT = 0 on an uneven Fermi-energy grid") | `--all`, `--affected`, `--format md`, `--from 2026-10-07`, `--old-until 2026-11-08` |
| `qe_density_formats.py` | the stored QE charge densities (`*qe_density.zip`) and their format, `.dat` or `.hdf5` (docs/QE_SERVER.md, "Charge-density formats") | `--format md` |
| `wannier_recipe_fields.py` | the stored Wannier recipes the strict reader (unknown top-level fields refused, from 1 Dec 2026) would refuse, with the unknown field | `--server` (required here), `--all`, `--format md`; `--folder <path>` checks files instead, outside the container |

Each writes its table (CSV, or Markdown with `--format md`) to standard output and a summary to standard error, which
stays on the console.

## How to run them: copy the script in, then run it

The same two commands on every server and platform (`<script>` is one of the three, `<out>` the table's file):

```
docker compose <compose options> cp tools/wb_audit/<script> api:/tmp/<script>
docker compose <compose options> exec -T api python -u /tmp/<script> [options] > <out>
```

- **Compose options:** a server: `-f deploy/docker-compose.yml --env-file deploy/.env`, run from the server's
  repository folder (the one deploy/update.sh runs from; the same on a server from before the rename, whose compose
  project keeps the old name); the local stack: `-f deploy/docker-compose.local.yml`.
- **`-T`** (no terminal): keeps the table (standard output) and the summary (standard error) apart, and the file free
  of terminal line ends. Without `-T` both land in the same stream.
- **A server whose checkout predates this folder:** copy the script to the server first
  (`scp tools/wb_audit/<script> <user>@<server>:/tmp/`), then give `/tmp/<script>` to `docker compose cp`.

Windows PowerShell (the local stack), saving the table as UTF-8. In Windows PowerShell 5.1 set the console to UTF-8
first (otherwise non-ASCII text such as a recipe name with "∥" comes out as "ΓÇû"), and use `Out-File -Encoding
utf8` (`>` writes UTF-16):

```
[Console]::OutputEncoding = [Text.Encoding]::UTF8
docker compose -f deploy/docker-compose.local.yml cp tools/wb_audit/kt0_uneven_grids.py api:/tmp/kt0_uneven_grids.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/kt0_uneven_grids.py --all | Out-File -Encoding utf8 kt0_audit.csv
docker compose -f deploy/docker-compose.local.yml cp tools/wb_audit/qe_density_formats.py api:/tmp/qe_density_formats.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/qe_density_formats.py | Out-File -Encoding utf8 densities.csv
docker compose -f deploy/docker-compose.local.yml cp tools/wb_audit/wannier_recipe_fields.py api:/tmp/wannier_recipe_fields.py
docker compose -f deploy/docker-compose.local.yml exec -T api python -u /tmp/wannier_recipe_fields.py --server --all | Out-File -Encoding utf8 wannier_recipes.csv
```

A server (Linux shell):

```
docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/wb_audit/kt0_uneven_grids.py api:/tmp/kt0_uneven_grids.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/kt0_uneven_grids.py > kt0_audit.csv
docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/wb_audit/qe_density_formats.py api:/tmp/qe_density_formats.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/qe_density_formats.py > densities.csv
docker compose -f deploy/docker-compose.yml --env-file deploy/.env cp tools/wb_audit/wannier_recipe_fields.py api:/tmp/wannier_recipe_fields.py
docker compose -f deploy/docker-compose.yml --env-file deploy/.env exec -T api python -u /tmp/wannier_recipe_fields.py --server > wannier_recipes.csv
```

The QE worker's own density format (for `qe_density_formats.py`): `docker compose -f deploy/docker-compose.yml
--env-file deploy/.env --profile qe exec -T worker-qe sh -c 'ldd "$(command -v pw.x)" | grep -c libhdf5'` (0: it
reads `.dat`; 1 or more: `.hdf5`). Wannier recipes in files: `python tools/wb_audit/wannier_recipe_fields.py --folder
<path> [--all] [--format md]` (recipe files, exports and zips, recursively; no container needed).

## Why not pipe the script in

The earlier form fed the script to `python -` on standard input (`python - < script`; in PowerShell `Get-Content
script | docker compose ... exec -T api python -`). From Windows PowerShell it hung on 2 Dec 2026 (the Windows stack,
`wannier_recipe_fields.py --server --all`: no output for 5 hours; the cp + exec form finished in seconds), though the
same form had worked for the kT = 0 audit on 27 Nov. None of the scripts reads standard input itself: `python -` reads
the whole script before running any of it, so a pipe whose end never reaches the container stalls it before the
first line. In a Linux shell, `< script` hands over a file and its end always arrives, so that form does work on a
server; the cp + exec form is still the one documented everywhere - one form for all platforms, nothing depending on
how a shell forwards a pipe through `docker compose exec`, and the script's own path in tracebacks.

Tests: server/tests/test_wb_kt0_audit.py, server/tests/test_qe_density_audit.py,
server/tests/test_wannier_recipe_audit_server.py, tests/test_wannier_recipe_audit.py.

Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India.
