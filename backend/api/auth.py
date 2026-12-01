"""JWT auth helpers for the SLAB API.

Tokens are signed with HS256 using settings.JWT_SECRET and carry the user's
primary key plus expiry. The frontend stores the token in localStorage and
sends it via `Authorization: Bearer <token>`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractBaseUser
from ninja.errors import HttpError
from ninja.security import HttpBearer

from audit import context as audit_context

User = get_user_model()


def issue_token(user: AbstractBaseUser) -> tuple[str, datetime]:
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.JWT_LIFETIME_HOURS)
    payload = {
        "sub": str(user.pk),
        "exp": int(expires_at.timestamp()),
        "iat": int(datetime.now(timezone.utc).timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, expires_at


# ---------------------------------------------------------------------------
# Superusers are platform accounts: they work only in SLAB Admin
# (admin.s-lab.cl) and never belong to a club (decided 2026-11-30). Club
# staff, including whoever administers a club, use the "Administrador" group.
# Without a membership the scoping helpers show every club at once, so a club
# screen would mix teams and invite editing the wrong one. Instead of auditing
# ~160 endpoints, the gate lives here: they may call only what SLAB Admin
# uses; everything else is 403.
# ---------------------------------------------------------------------------
API_PREFIX = "/api"

# (method or "*", path prefix relative to /api). A prefix ending in "/"
# matches its subtree; otherwise it must match the whole path.
PLATFORM_ADMIN_ALLOWED: tuple[tuple[str, str], ...] = (
    ("*", "/auth/"),            # me, refresh, password change
    ("*", "/platform/"),        # clubs, template, categories, departments
    ("GET", "/admin/usage"),    # Uso
    ("*", "/users"),            # Usuarios de un club (?club_id=)
    ("*", "/users/"),           # meta, edit, reset-password
    ("GET", "/categories"),     # scope pickers / Uso filter (?club_id=)
    ("GET", "/clubs/"),         # /clubs/{id}/departments|positions pickers
)

PLATFORM_ADMIN_FORBIDDEN_MSG = (
    "Esta es una cuenta de administración de la plataforma: solo puede usar "
    "SLAB Admin. Para trabajar dentro de un club, ingresa con una cuenta del club."
)


def is_platform_admin(user) -> bool:
    return bool(user.is_superuser)


def platform_admin_may_call(method: str, path: str) -> bool:
    if path.startswith(API_PREFIX):
        path = path[len(API_PREFIX):]
    for allowed_method, prefix in PLATFORM_ADMIN_ALLOWED:
        if allowed_method not in ("*", method.upper()):
            continue
        if path == prefix.rstrip("/") or (prefix.endswith("/") and path.startswith(prefix)):
            return True
    return False


# ---------------------------------------------------------------------------
# Club hosts (core.tenancy): the frontend sends the club label of the host it
# runs on (talleres.s-lab.cl → "talleres") as X-SLAB-Club. An account from
# another club is refused there — data scoping already keeps it inside its
# own club, this keeps the address honest too. /auth/ stays open so the
# frontend can still read /auth/me and hand the session to the right host.
# ---------------------------------------------------------------------------
CLUB_HOST_HEADER = "X-SLAB-Club"

WRONG_CLUB_HOST_MSG = (
    "Esta cuenta pertenece a otro club. Ingresa desde la dirección de tu club."
)


def club_host_matches(user, request) -> bool:
    host_club = (request.headers.get(CLUB_HOST_HEADER) or "").strip().lower()
    if not host_club:
        return True
    path = request.path[len(API_PREFIX):] if request.path.startswith(API_PREFIX) else request.path
    if path.startswith("/auth/"):
        return True
    from core.models import StaffMembership

    club_sub = (StaffMembership.objects.filter(user=user)
                .values_list("club__subdomain", flat=True).first())
    # A club without a subdomain has no host of its own to enforce.
    return not club_sub or club_sub == host_club


class JWTAuth(HttpBearer):
    def authenticate(self, request, token: str):
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
            )
        except jwt.PyJWTError:
            return None
        user = User.objects.filter(pk=payload.get("sub"), is_active=True).first()
        if user is None:
            return None
        if is_platform_admin(user):
            if not platform_admin_may_call(request.method, request.path):
                raise HttpError(403, PLATFORM_ADMIN_FORBIDDEN_MSG)
        elif not club_host_matches(user, request):
            raise HttpError(403, WRONG_CLUB_HOST_MSG)
        request.user = user
        audit_context.set_user(user)
        return user


jwt_auth = JWTAuth()
