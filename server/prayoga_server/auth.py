# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Who is calling: bearer tokens from Keycloak (OpenID Connect), or dev tokens for local development.

The browser logs in with Keycloak (authorization code + PKCE) and sends ``Authorization: Bearer <access token>``.
The API checks the token's signature against Keycloak's public keys (JWKS), its issuer, expiry and client,
then finds or creates the matching user. Keycloak holds passwords, e-mail verification and Google/ORCID
sign-in; the database here holds the plan, limits and role.

Dev mode (``PRAYOGA_AUTH_MODE=dev``, refused when ``PRAYOGA_ENV=prod``): ``POST /api/auth/dev-login`` returns a
token for any e-mail, so the platform can be tried without Keycloak.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import get_db, utcnow
from .models import Plan, User, audit

DEV_ISSUER = "prayoga-dev"


@dataclass
class Identity:
    sub: str
    email: str = ""
    name: str = ""
    roles: List[str] = field(default_factory=list)
    organization: str = ""          # "Organization(s) affiliated with" of the registration form
    country: str = ""               # (Keycloak user profile, deploy/keycloak/user_profile.py; token claims)
    teach: bool = False             # "I want to teach with PRAYOGA" ticked at registration: a teacher request
    student: bool = False           # "I'm joining PRAYOGA as a student in a course": illustrative projects closed


class AuthError(Exception):
    pass


_jwks_client = None


def _jwks(settings: Settings):
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(settings.jwks_url, cache_keys=True, lifespan=3600)
    return _jwks_client


def set_jwks_client(client) -> None:
    """Replace the JWKS client (tests)."""
    global _jwks_client
    _jwks_client = client


def make_dev_token(settings: Settings, email: str, name: str = "", admin: bool = False, hours: int = 12,
                   organization: str = "", country: str = "", teach: bool = False, student: bool = False) -> str:
    if settings.auth_mode != "dev" or settings.env == "prod":
        raise AuthError("dev tokens are disabled")
    now = int(time.time())
    return jwt.encode({"iss": DEV_ISSUER, "sub": f"dev:{email.lower()}", "email": email.lower(), "name": name,
                       "organization": organization, "country": country, **({"teach": "yes"} if teach else {}),
                       **({"student": "yes"} if student else {}),
                       "roles": [settings.admin_role] if admin else [], "iat": now, "exp": now + hours * 3600},
                      settings.secret_key, algorithm="HS256")


def verify_token(token: str, settings: Settings) -> Identity:
    try:
        if settings.auth_mode == "dev":
            c = jwt.decode(token, settings.secret_key, algorithms=["HS256"], issuer=DEV_ISSUER,
                           options={"require": ["exp", "sub"]})
            return Identity(c["sub"], c.get("email", ""), c.get("name", ""), list(c.get("roles", [])),
                            _claim(c, "organization"), _claim(c, "country"), _flag(c, "teach"),
                            _flag(c, "student"))
        key = _jwks(settings).get_signing_key_from_jwt(token).key
        c = jwt.decode(token, key, algorithms=["RS256", "ES256"], issuer=settings.oidc_issuer,
                       options={"require": ["exp", "sub", "iss"], "verify_aud": False}, leeway=30)
    except jwt.PyJWTError as exc:
        raise AuthError(f"invalid token: {exc}") from None
    aud = c.get("aud") or []
    aud = [aud] if isinstance(aud, str) else list(aud)
    if settings.oidc_client_id not in aud and c.get("azp") != settings.oidc_client_id:
        raise AuthError("token was not issued for this application")
    roles = list((c.get("realm_access") or {}).get("roles", []))
    roles += list(((c.get("resource_access") or {}).get(settings.oidc_client_id) or {}).get("roles", []))
    name = c.get("name") or " ".join(x for x in (c.get("given_name"), c.get("family_name")) if x) \
        or c.get("preferred_username", "")
    return Identity(c["sub"], (c.get("email") or "").lower(), name, roles,
                    _claim(c, "organization"), _claim(c, "country"), _flag(c, "teach"),
                    _flag(c, "student"))


def _flag(claims: dict, key: str) -> bool:
    """A tick box of the registration form: Keycloak sends the ticked option ("yes"), as a string or a list."""
    v = claims.get(key)
    vals = v if isinstance(v, (list, tuple)) else [v]
    return any(x is True or str(x).strip().lower() in ("yes", "true", "on", "1") for x in vals if x is not None)


def _claim(claims: dict, key: str, limit: int = 255) -> str:
    """A text claim (a list - a multivalued attribute - is joined with "; "), trimmed; "" when missing."""
    v = claims.get(key)
    if isinstance(v, (list, tuple)):
        v = "; ".join(str(x) for x in v if x)
    return str(v or "").strip()[:limit]


def user_for_identity(db: Session, ident: Identity, settings: Settings) -> User:
    """Find the user of a verified identity, creating it on first login (default plan)."""
    user = db.query(User).filter(User.sub == ident.sub).one_or_none()
    is_admin = settings.admin_role in ident.roles or (ident.email and ident.email in
                                                     [e.lower() for e in settings.bootstrap_admins])
    if user is None:
        plan = db.query(Plan).filter(Plan.key == settings.default_plan).one_or_none()
        if plan is None:
            from .entitlements import seed_plans
            seed_plans(db)
            plan = db.query(Plan).filter(Plan.key == settings.default_plan).one()
        user = User(sub=ident.sub, email=ident.email, name=ident.name, plan_id=plan.id,
                    role="admin" if is_admin else "user",
                    status="active" if (is_admin or not settings.require_approval) else "pending")
        db.add(user)
        try:
            db.flush()
        except IntegrityError:            # the browser's first requests arrive together: another one created it
            db.rollback()
            user = db.query(User).filter(User.sub == ident.sub).one()
        else:
            audit(db, user.id, "user.created", str(user.id), email=user.email, status=user.status)
            from .groups import join_by_domain
            join_by_domain(db, user)                         # the groups of the e-mail's domain (G3)
            from .site import site_type
            kind = site_type()                              # the site type (site.py): research has no tick boxes
            if kind == "edu" and not is_admin:              # an education site: new accounts are students
                user.student_signup = True
            if kind != "research" and ident.student and not is_admin:   # "joining as a student": illustrative closed
                user.examples_closed = user.student_signup = True
                audit(db, user.id, "user.examples_closed", str(user.id), by="registration")
            if kind != "research" and ident.teach and not is_admin:     # the tick box: a request for the admin
                from .classes import file_teacher_request
                file_teacher_request(db, user, 'Ticked "I want to teach with PRAYOGA" when registering.')
    if ident.email and ident.email != user.email:           # keep the profile in step with Keycloak
        user.email = ident.email
    if ident.name and ident.name != user.name:
        user.name = ident.name
    if ident.organization and ident.organization != user.organization:     # registration fields (Keycloak)
        user.organization = ident.organization
    if ident.country and ident.country != user.country:
        user.country = ident.country[:80]
    if is_admin and user.role != "admin":
        user.role = "admin"
        audit(db, user.id, "user.admin_from_identity", str(user.id))
    last = user.last_login
    if last is None or (utcnow() - last).total_seconds() > 300:
        user.last_login = utcnow()
    db.commit()
    db.refresh(user)
    return user


def bearer(request: Request) -> Optional[str]:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return None           # tokens only in the header (never in URLs, which end up in logs)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    settings = get_settings()
    token = bearer(request)
    if not token:
        raise HTTPException(401, "Not logged in.", headers={"WWW-Authenticate": "Bearer"})
    try:
        ident = verify_token(token, settings)
    except AuthError as exc:
        raise HTTPException(401, str(exc), headers={"WWW-Authenticate": "Bearer"}) from None
    user = user_for_identity(db, ident, settings)
    if user.status == "disabled":
        raise HTTPException(403, f"Your account is disabled. Contact {settings.support_email}.")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Administrators only.")
    return user
