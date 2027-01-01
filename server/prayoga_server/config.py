# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Settings, read from environment variables with the prefix PRAYOGA_ (or a .env file).

Example (development, everything on one machine):

    PRAYOGA_DATABASE_URL=sqlite:///./data/prayoga.db
    PRAYOGA_AUTH_MODE=dev

Production (see deploy/.env.example): PostgreSQL, Redis, files on disk or in S3, Keycloak (auth_mode=oidc) and a real
secret key. ``Settings.check()`` refuses unsafe combinations such as dev logins in production.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

try:                                                   # COMPAT(prayog): old PRAYOG_* names in a local .env file
    import prayoga_legacy as _prayoga_legacy
    _prayoga_legacy.promote_env_file(".env")
except ImportError:
    pass


_DEFAULT_DB = "sqlite:///./data/prayoga.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PRAYOGA_", env_file=".env", extra="ignore")

    env: str = "dev"                                   # "dev" or "prod"
    secret_key: str = "dev-only-change-me"             # signs dev tokens and local upload links
    public_url: str = "http://localhost:8000"          # how browsers reach the API (used in upload links)
    cors_origins: List[str] = ["http://localhost:5173", "http://localhost:8080"]
    also_domains: str = ""                             # other names the site is served under (space-separated);
                                                       # their https:// origins are allowed too (deploy/Caddyfile)

    # database and job queue
    database_url: str = _DEFAULT_DB
    redis_url: str = "redis://localhost:6379/0"
    celery_eager: bool = False                         # run jobs inline (tests, single-process demos)
    eager_job_threads: int = 1                         # maths-library threads per job in eager mode (threads.py)

    # login
    auth_mode: str = "dev"                             # "oidc" (Keycloak) or "dev" (local development only)
    oidc_issuer: str = ""                              # e.g. https://login.example.org/realms/prayoga
    oidc_jwks_url: str = ""                            # default: <issuer>/protocol/openid-connect/certs
    oidc_client_id: str = "prayoga-web"                # tokens must be issued for this client (aud or azp)
    admin_role: str = "prayoga-admin"                  # realm or client role that makes a user an admin
    bootstrap_admins: List[str] = []                   # e-mails that are always admins (first set-up)
    # new accounts wait for an admin before they can compute: on by default (a server open to registration); the local
    # Docker stack and the tests set it false
    require_approval: bool = True
    # the site type (groups G1): "research" (no classes or studies: their pages and routes are gone, no student / teacher
    # tick boxes at sign-up), "edu" (new accounts are students; teacher on request) or "both" (the live site today).
    # See site.py: switching to research is refused while classes or studies exist
    site: str = "both"
    default_plan: str = "base"
    support_email: str = "support@prayoga-qp.in"        # shown to users (web page footer, account messages)
    # admins may open every project read-only (support; each view is logged in the audit log); false: admins see
    # metadata only (users, plans and quotas, job status in the admin pages)
    admin_can_view_projects: bool = True

    # storage
    storage_backend: str = "local"                     # "local" or "s3"
    storage_dir: str = "./data/storage"
    # a read-only folder on the server (local installs) from which administrators import Wannier runs without
    # uploading them (deploy/import/README.md); None: off
    import_dir: Optional[str] = None
    s3_endpoint_url: Optional[str] = None              # other S3-compatible stores; AWS: leave empty
    s3_bucket: str = "prayoga"
    s3_region: str = "ap-south-1"
    s3_access_key: Optional[str] = None
    s3_secret_key: Optional[str] = None
    s3_public_endpoint_url: Optional[str] = None       # endpoint browsers use for presigned links, if different
    upload_url_ttl_s: int = 900
    work_dir: str = "./data/work"                      # scratch space of the workers
    # the most the work folder may hold, GB (0: no cap). Inside Docker Desktop the containers see a virtual disk
    # (df there shows its size, ~1 TB, not the host drive's free space), so set this below the host drive's free space:
    # new QE jobs are refused above it, and administrators are told at 90 % (workdirs.py)
    work_max_gb: float = 0.0
    # model files the API reads itself (Properties / NEGF checks; model_files.py): uploads larger than this are
    # refused (models made or imported on this server are not: they are the server's own); the memory one read may
    # take (0: half of what is free now); how many models stay loaded
    model_upload_max_mb: int = 20
    model_load_max_mb: int = 0
    model_cache: int = 2
    # course packages (groups G9): the starting files of one assignment at most this (export refuses more, import too)
    package_max_mb: float = 10
    param_sets_dir: str = "./data/param-sets"          # SKFitter starting-value sets changed / added by the admin
    examples_dir: str = ""                             # illustrative projects (examples/skfitter/<id>/); empty: the
                                                       # repository's examples/ folder

    # Quantum ESPRESSO (SKFitter's "Generate Quantum ESPRESSO data"): a worker serving the "qe" queue runs one job at
    # a time (deploy/docker-compose.yml, service worker-qe)
    qe_available: bool = False                         # true when a QE worker is deployed (else the option is off)
    qe_pseudo_dirs: List[str] = ["./data/pseudo"]      # the pseudopotential library (UPF files; sources/*.json)
    qe_nprocs: int = 2                                 # MPI processes of one QE job
    qe_cpus: float = 0.0                               # the QE worker's CPU share (QE_CPUS): the API's estimates use the
                                                       # processes the worker will start (it reads its own cgroup too)
    qe_spare_cpus: int = 2                             # CPUs a QE job leaves free on the machine (or Docker VM)
                                                       # for the other services and small jobs (qe_processes())
    # a second, small QE worker (queue "qe-small", deploy/docker-compose.local.yml worker-qe-small): runs whose rough
    # time on qe_small_nprocs processes is at most qe_small_minutes go there, so short runs need not wait behind a long
    # one. 0 minutes: off (every run on the main QE worker); switch it on only where worker-qe-small runs
    qe_small_nprocs: int = 4
    qe_small_minutes: float = 0
    qe_small_memory: str = ""                         # the small QE worker's memory cap ("6g"; empty: not checked)
    qe_queue_choice: bool = True                       # QE_QUEUE_CHOICE: false hides the Run section's Queue choice for
                                                       # everyone (plan limit dft.queue_choice; site admins)
    qe_memory: str = ""                                # the QE worker's memory ("6g", "6000m"; empty: not known)
    qe_bin_dir: str = ""                               # folder with pw.x and projwfc.x (empty: found on PATH)
    qe_natx: int = 0                                   # the QE build's natx (most atoms with a HUBBARD card); 0: the
                                                       # worker image's, prayoga_dft.qe.QE_NATX (conda-forge QE: 50)
    qe_max_queue: int = 20                             # QE jobs waiting at most (all users); more are refused

    # structure databases of the DFT module (searched by the server, results cached): the Crystallography Open
    # Database, OPTIMADE providers (name -> base URL) and the Materials Project (only with an API key: the admin's,
    # stored in the Admin console, or a user's own for one project). Keys are stored encrypted with secret_key.
    structure_databases: List[str] = ["cod", "optimade", "mp"]
    cod_url: str = "https://www.crystallography.net/cod"
    mp_api_url: str = "https://api.materialsproject.org"
    optimade_providers: Dict[str, str] = {
        "Alexandria (PBE)": "https://alexandria.icams.rub.de/pbe",
        "Alexandria (PBEsol)": "https://alexandria.icams.rub.de/pbesol",
        "Materials Cloud MC3D (PBEsol)": "https://optimade.materialscloud.org/main/mc3d-pbesol-v2",
        "Materials Cloud MC2D (2D materials)": "https://optimade.materialscloud.org/main/mc2d",
        "OQMD": "https://oqmd.org/optimade",
        "JARVIS-DFT": "https://jarvis.nist.gov/optimade/jarvisdft",
    }
    db_timeout_s: float = 25.0                         # one request to a database
    db_cache_hours: float = 24.0                       # searches and structures are kept this long (Redis, else memory)
    db_searches_per_minute: int = 20                   # per user (searches and structures together)

    # clean-up and notices
    expiry_warning_days: int = 7
    pending_upload_ttl_hours: int = 24
    smtp_host: Optional[str] = None                    # e-mail notices are sent only when this is set
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_from: str = "PRAYOGA <no-reply@localhost>"

    # similar answers (1.0.1): a phrase in this share of a question's answers or more is common phrasing and is left out
    # (prayoga_server.similarity; the classes guide). 0.7: lower hides copying by a large group from one source
    similarity_common_share: float = 0.7

    def check(self) -> "Settings":
        if self.env == "prod":
            problems = []
            if self.auth_mode != "oidc":
                problems.append("PRAYOGA_AUTH_MODE must be 'oidc' in production")
            if self.secret_key in ("", "dev-only-change-me") or len(self.secret_key) < 32:
                problems.append("PRAYOGA_SECRET_KEY must be set to a random value of at least 32 characters")
            if self.database_url.startswith("sqlite"):
                problems.append("PRAYOGA_DATABASE_URL must point to PostgreSQL in production")
            if not self.public_url.startswith("https://"):
                problems.append("PRAYOGA_PUBLIC_URL must be the site's https:// address in production")
            if "*" in self.cors_origins:
                problems.append("PRAYOGA_CORS_ORIGINS must name the site, not '*', in production")
            if problems:
                raise RuntimeError("Unsafe production settings: " + "; ".join(problems))
        if self.auth_mode == "oidc" and not self.oidc_issuer:
            raise RuntimeError("PRAYOGA_OIDC_ISSUER is required when PRAYOGA_AUTH_MODE=oidc")
        if self.auth_mode not in ("oidc", "dev"):
            raise RuntimeError("PRAYOGA_AUTH_MODE must be 'oidc' or 'dev'")
        if self.site not in ("research", "edu", "both"):
            raise RuntimeError("PRAYOGA_SITE must be 'research', 'edu' or 'both'")
        if not 0 < self.similarity_common_share <= 1:
            raise RuntimeError("PRAYOGA_SIMILARITY_COMMON_SHARE must be above 0 and at most 1")
        if self.storage_backend not in ("local", "s3"):
            raise RuntimeError("PRAYOGA_STORAGE_BACKEND must be 'local' or 's3'")
        return self

    @property
    def jwks_url(self) -> str:
        return self.oidc_jwks_url or self.oidc_issuer.rstrip("/") + "/protocol/openid-connect/certs"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    old_db = Path("./data/prayog.db")                    # COMPAT(prayog): a development database from before the rename
    if s.database_url == _DEFAULT_DB and not Path("./data/prayoga.db").exists() and old_db.exists():
        s.database_url = "sqlite:///" + old_db.as_posix()   # COMPAT(prayog)
    for name in s.also_domains.split():
        origin = "https://" + name.strip().rstrip("/").removeprefix("https://")
        if origin not in s.cors_origins:
            s.cors_origins = [*s.cors_origins, origin]
    return s.check()


def container_cpus() -> tuple:
    """(CPUs this process may run on, its CPU quota or None): sched_getaffinity / os.cpu_count, and the cgroup
    quota that docker's ``cpus:`` sets (v2 cpu.max, v1 cpu.cfs_quota_us / cpu.cfs_period_us)."""
    import os
    try:
        total = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        total = os.cpu_count() or 1
    quota = None
    try:
        with open("/sys/fs/cgroup/cpu.max") as f:
            q, period = f.read().split()[:2]
        if q != "max":
            quota = int(q) / int(period)
    except (OSError, ValueError):
        try:
            with open("/sys/fs/cgroup/cpu/cpu.cfs_quota_us") as f:
                q = int(f.read())
            with open("/sys/fs/cgroup/cpu/cpu.cfs_period_us") as f:
                period = int(f.read())
            if q > 0 and period > 0:
                quota = q / period
        except (OSError, ValueError):
            pass
    return total, quota


def qe_processes(s: "Settings", cpus: Optional[tuple] = None) -> tuple:
    """(MPI processes for a QE job, why fewer than qe_nprocs or ""): at most qe_nprocs, at most the worker's CPU
    quota (docker ``cpus:``, QE_CPUS) and never the machine's last qe_spare_cpus CPUs, so other services and small
    jobs still get a CPU while a long run goes. One OpenMP thread per process (the image sets OMP_NUM_THREADS=1)."""
    total, quota = cpus if cpus is not None else container_cpus()
    if float(getattr(s, "qe_cpus", 0) or 0) > 0:                      # the QE worker's share, as the API (no such quota) knows it
        quota = min(quota, float(s.qe_cpus)) if quota else float(s.qe_cpus)
    want = max(1, int(s.qe_nprocs))
    caps = [(max(1, total - max(0, int(s.qe_spare_cpus))), f"{total} CPUs less {s.qe_spare_cpus} kept free")]
    if quota:
        caps.append((max(1, int(quota)), f"the QE worker's share of {quota:g} CPUs (QE_CPUS)"))
    n, why = want, ""
    for cap, reason in caps:
        if cap < n:
            n, why = cap, reason
    return n, (f"{n} processes instead of QE_NPROCS={want}: {why}" if why else "")

