# PRAYOG → PRAYOGA (November 2026)

The project was renamed from PRAYOG (PRAYOG-QP) to **PRAYOGA**. This page lists what changed, what was kept on
purpose and why, and the compatibility layer that keeps the old names working for one release.

## The name

PRAYOGA stands for **Platform for Research and Academia: Yoga of Gyana and Application**. The name and its expansion are kept in one place: `prayoga_branding` (Python;
`prayoga_tb.branding` re-exports it), `web/src/lib/branding.ts` (the web app) and `web/public/branding.json` (the
static pages; written by `tools/branding/make_branding_json.py`). `tests/test_branding_expansion.py` checks that they
agree and that no other wording of the expansion is in the repository.

How to write it:

1. In running text (docs, descriptions, about pages): as above, with no capitals or marks inside words.
2. Where the acronym is the point (the about page's heading or intro, the splash screen, slides): the letters that
   make up PRAYOGA - P, R, A, Yo, G, A - in bold, or in the accent colour in a user interface:
   **P**latform for **R**esearch and **A**cademia: **Yo**ga of **G**yana and **A**pplication.
   "Yo" is marked as two letters; its "o" stays lower case - the mark shows the two-letter choice is deliberate.
3. On a title line showing the expansion, the same rule. The logo image stays as it is ("PRAYOGA" only).

The user interfaces render the marked form from the mark ranges in those files (the web's `<Expansion marked />`,
the launcher's splash and About box), never from hand-written markup.

## What changed

| Old | New |
|---|---|
| packages `prayog_tb`, `prayog_dft`, `prayog_negf`, `prayog_wannier`, `prayog_properties`, `prayog_server` | `prayoga_*` (folders moved) |
| distribution `prayog-core` | `prayoga-core` |
| environment variables `PRAYOG_*` | `PRAYOGA_*` |
| display names "PRAYOG-QP", "PRAYOG" | "PRAYOGA"; desktop apps "PRAYOGA Materials", "PRAYOGA Transport", "PRAYOGA QTetris" (files PRAYOGA-Materials, ...) |
| domain `prayog-qp.in`, support address at it | `prayoga-qp.in` |
| `prayog_launcher.py`, `packaging/prayog.spec`, launcher flags `--prayog-app`, `--prayog-selftest` | `prayoga_*`, `--prayoga-*` |
| images `prayog-server`, `prayog-web`, `prayog-qe-worker` | `prayoga-*` |
| Celery tasks `prayog.*`, web storage keys `prayog.*` | `prayoga.*` |
| server paths `/opt/prayog`, `/var/backups/prayog`, dump `prayog.dump` (new installs) | `/opt/prayoga`, `/var/backups/prayoga`, `prayoga.dump` |
| Keycloak realm / client / admin role, Postgres database (new installs) | `prayoga`, `prayoga-web`, `prayoga-admin`, `prayoga` |
| repository `github.com/sundeep-kapila/PRAYOG-Code` | `github.com/prayoga-qp/prayoga` (moved after this rename) |
| images | `ghcr.io/prayoga-qp/prayoga-server`, `-web`, `-qe-worker` (optional mirror: Docker Hub `prayogaqp/…`) |
| PyPI | `prayoga-core` (the distribution; `prayoga` is held as well) |

## Kept on purpose

- **File-format markers, when reading** (`"format": "prayog-qe-recipe"`, `prayog-sk-model`, `prayog-tb-model`, ...):
  they identify file formats, are in every project saved before 1.0 and in the examples, and five of them are shared
  with SKFitter. The change was made in two steps (issue 38): first SKFitter (1.1.4) and PRAYOGA read both `prayog-…`
  and `prayoga-…`; since 1.0 PRAYOGA writes `prayoga-…` and still reads both. The example files keep `prayog-…`: their
  recipes and summaries record the SHA-256 of the model files as written.
- **The vault's key-derivation salt** (`server/prayoga_server/vault.py`): a new value would make every stored secret
  unreadable.
- **Installs made before the rename** (`deploy/docker-compose.yml`): compose project `prayog`, volumes `prayog_*` (now
  named explicitly), Postgres database / owner `prayog` and Keycloak realm `prayog` (client `prayog-web`, role
  `prayog-admin`) - the defaults when `PRAYOGA_VOLUME_PREFIX` / `PRAYOGA_DB_NAME` / `PRAYOGA_KEYCLOAK_REALM` are not
  set. New installs set all three to `prayoga` (`deploy/.env.example`): volumes `prayoga_*`. The local stack keeps project `prayog-local` and database `prayog`.
- The local folder name `PRAYOG-Code` in a few machine-specific paths (a folder on one computer).
- `made_by` labels in generated example data.

## Upgrading a server installed before the rename

1. Before the update: `docker volume ls | grep prayog` shows `prayog_pgdata`, `prayog_files`, `prayog_work`,
   `prayog_redisdata` (from Valkey on: `prayog_valkeydata`), `prayog_caddy_data`. If the names differ, stop: the
   server was set up another way.
2. In `deploy/.env`, leave `PRAYOGA_VOLUME_PREFIX`, `PRAYOGA_DB_NAME` and `PRAYOGA_KEYCLOAK_REALM` UNSET (or set each
   to `prayog`). Do not copy them from `.env.example`: `prayoga` there would start the server with empty volumes, an
   empty database and a second Keycloak realm. The old `PRAYOG_*` keys keep working for one release; to rename them:
   `sed -i 's/^PRAYOG_/PRAYOGA_/' deploy/.env`.
3. `deploy/update.sh`, then check that the projects and accounts are there.

## Compatibility layer (one release)

| Old name | Still works through | Where |
|---|---|---|
| `import prayog_tb` (and the other five), `prayog_tb.model`, ... | the same module objects as `prayoga_*`, one DeprecationWarning | `compat/prayog_*`, `compat/prayoga_legacy` (`alias_package`) |
| `PRAYOG_*` variables | copied to `PRAYOGA_*` when those are not set (the new value wins; warnings name the old ones) | `prayoga_legacy.promote_env()`: each package's `__init__`, the launcher, the spec, `tests/_paths.py`, `server/tests/conftest.py`; a local `.env`: `promote_env_file` in `config.py`; compose: `${PRAYOGA_X:-${PRAYOG_X}}` |
| launcher flags `--prayog-app`, `--prayog-selftest` | mapped to the new flags | `prayoga_launcher.py` |
| Celery tasks `prayog.run_job`, `prayog.cleanup`, `prayog.reap_stale_jobs` | registered as aliases | `server/prayoga_server/worker.py` |
| browser keys `prayog.devToken`, `prayog.edges.<project>` | moved to the new key on first read | `web/src/lib/legacyStorage.ts` |
| development database `./data/prayog.db` | used when `prayoga.db` does not exist | `server/prayoga_server/config.py` |
| backups with `prayog.dump`, folder `/var/backups/prayog` | restored / used when only the old one exists | `deploy/restore.sh`, `deploy/backup.sh` |

Tests: `tests/test_prayog_compat.py`, `server/tests/test_prayog_compat_server.py`, `web/src/lib/legacyStorage.test.ts`;
`tests/test_no_prayog_left.py` checks that the old name is left only where it was kept.

**Removal** (the release after): delete `compat/` and every line marked `COMPAT(prayog)`; the compat entries of
`pyproject.toml` (`[tool.setuptools.package-dir]`, `packages`) and `server/Dockerfile` (`COPY compat`); the three
compat test files and `web/src/lib/legacyStorage.ts` (use plain storage calls); the `${PRAYOG_X}` fallbacks in the
compose files; then shrink the allow-list of `tests/test_no_prayog_left.py`. Keep the database / realm defaults of
installs from before the rename as long as such installs exist.
