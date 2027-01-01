# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The API application.

    uvicorn prayoga_server.main:app --host 0.0.0.0 --port 8000

API documentation (generated): /api/docs
"""
from __future__ import annotations

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import __version__, db
from .access import Denied
from .auth import AuthError, make_dev_token
from .config import get_settings
from .entitlements import LimitError, seed_plans
from .products import load_products
from .quotas import AccountError


class DevLoginIn(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    name: str = ""
    admin: bool = False
    organization: str = Field("", max_length=255)
    country: str = Field("", max_length=80)
    teach: bool = False            # the registration tick box "I want to teach with PRAYOGA" (a teacher request)
    student: bool = False          # the tick box "I'm joining PRAYOGA as a student in a course"


def create_app(init_db: bool = True) -> FastAPI:
    settings = get_settings()
    load_products()
    if init_db:
        if settings.database_url.startswith("sqlite"):
            db.create_all()                       # development; production runs "alembic upgrade head"
        with db.session_factory()() as s:
            seed_plans(s)
            from .site import check_switch
            check_switch(s)                     # a research site over classes or studies: refused (site.py)
        if settings.storage_backend == "s3":
            from .storage import get_storage
            get_storage().ensure_bucket()

    app = FastAPI(title="PRAYOGA", version=__version__, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def _site_type(request: Request, call_next):
        """A research site has no classes, assignments, marks or studies: their routes answer 404 (site.py)."""
        from . import site
        if not site.classes_on() and site.is_class_path(request.url.path):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        return await call_next(request)

    @app.exception_handler(LimitError)
    async def _limit(_req: Request, exc: LimitError):
        return JSONResponse(exc.as_dict(), status_code=403)

    @app.exception_handler(AccountError)
    async def _account(_req: Request, exc: AccountError):
        return JSONResponse({"detail": str(exc)}, status_code=403)

    @app.exception_handler(Denied)
    async def _denied(_req: Request, exc: Denied):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    from .packages import PackageError

    @app.exception_handler(PackageError)
    async def _package(_req: Request, exc: PackageError):
        return JSONResponse({"detail": "This package cannot be used: " + "; ".join(exc.problems[:5])
                             + ("; ..." if len(exc.problems) > 5 else ""), "problems": exc.problems}, status_code=422)

    @app.exception_handler(ValueError)
    async def _value(_req: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    meta = APIRouter(tags=["meta"])

    @meta.get("/health")
    def health():
        return {"ok": True, "version": __version__, "auth": settings.auth_mode}

    @meta.post("/auth/dev-login")
    def dev_login(body: DevLoginIn):
        """Development only: a token for any e-mail (refused unless PRAYOGA_AUTH_MODE=dev)."""
        try:
            token = make_dev_token(settings, body.email, body.name, body.admin,
                                   organization=body.organization, country=body.country, teach=body.teach,
                                   student=body.student)
        except AuthError as exc:
            raise HTTPException(404, str(exc)) from None
        return {"access_token": token, "token_type": "bearer"}

    @meta.get("/auth/config")
    def auth_config():
        """What the web front end needs to start a login."""
        return {"mode": settings.auth_mode, "issuer": settings.oidc_issuer, "client_id": settings.oidc_client_id,
                "support_email": settings.support_email, "site": get_settings().site}

    @meta.get("/site")
    def site_info():
        """The site type (research / edu / both) and what it means for the web app; open before signing in."""
        from . import site
        return site.info()

    from .api import (admin, admin_examples, admin_paramsets, admin_services, answers, classes, dft, examples, feedback,
                      groups, jobs, marks, me, members, negf, packages, projects, properties, references, similarity,
                      skfitter, study, wannier)
    for r in (meta, me.router, projects.router, members.router, jobs.router, skfitter.router, dft.router,
              negf.router, properties.router, wannier.router,
              references.router, examples.router, admin.router, admin_paramsets.router, admin_examples.router,
              admin_services.router, feedback.router, classes.router, answers.router,
              study.router, marks.router, groups.router, packages.router, similarity.router):
        app.include_router(r, prefix="/api")
    return app


def __getattr__(name):                            # "uvicorn prayoga_server.main:app" builds the app on first use
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
