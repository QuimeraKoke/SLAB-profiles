"""One subdomain per club: talleres.s-lab.cl, uchile.s-lab.cl, …

DNS (*.s-lab.cl) and Railway (the wildcard domain on the frontend service)
are configured once; a club only needs `Club.subdomain` to get its own host.
The host is routing and branding, not the security boundary — data scoping
still comes from the user's StaffMembership. The API adds a second check
(`api.auth`): a request made from one club's host with another club's
account is refused.

The base domain is settings.TENANT_BASE_DOMAIN: the env var, or — when
unset — FRONTEND_BASE_URL without its first label (https://uchile.s-lab.cl →
s-lab.cl), so prod needs no new variable. CORS accepts every host under it.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.text import slugify

# Hosts that are not clubs (and labels a club must never take).
RESERVED = frozenset({
    "admin", "api", "app", "backend", "cdn", "dev", "ftp", "mail", "smtp",
    "staging", "static", "status", "www",
})

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

# Leading words that don't identify a club: "Club Atlético Talleres" →
# "talleres", "CD Huachipato" → "huachipato".
_NOISE = {"club", "atletico", "deportivo", "deportes", "social", "cd", "ca", "fc",
          "cf", "csd", "sad", "de", "del", "y"}


class SubdomainError(ValueError):
    pass


def normalize(value: str) -> str:
    """The subdomain as stored, or SubdomainError with a message for the UI."""
    sub = (value or "").strip().lower()
    if not _LABEL.match(sub):
        raise SubdomainError(
            "El subdominio solo puede tener letras minúsculas, números y guiones "
            "(sin empezar ni terminar con guion).")
    if sub in RESERVED:
        raise SubdomainError(f"«{sub}» está reservado. Elige otro subdominio.")
    return sub


def taken(sub: str, *, exclude=None) -> bool:
    from core.models import Club

    qs = Club.objects.filter(subdomain=sub)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.exists()


def suggest(name: str, *, exclude=None) -> str:
    """A free subdomain derived from the club's name."""
    words = slugify(name).split("-")
    core_words = [w for w in words if w and w not in _NOISE] or [w for w in words if w]
    base = "-".join(core_words)[:55].strip("-") or "club"
    if base in RESERVED:
        base = f"{base}-club"
    candidate, n = base, 2
    while taken(candidate, exclude=exclude):
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def validate_for(club, value: str | None, *, name: str | None = None) -> str:
    """Normalized + free subdomain for `club` (None = new club). An empty
    value gets a suggestion from `name`."""
    if not (value or "").strip():
        return suggest(name or (club.name if club else ""), exclude=club)
    sub = normalize(value)
    if taken(sub, exclude=club):
        raise SubdomainError(f"El subdominio «{sub}» ya lo usa otro club.")
    return sub


# ── URLs ─────────────────────────────────────────────────────────────────

def _frontend() -> tuple[str, str]:
    parts = urlsplit(settings.FRONTEND_BASE_URL)
    return parts.scheme or "https", parts.netloc


def base_domain() -> str:
    """s-lab.cl in prod; '' when there is no tenant split (local dev).
    Resolved in settings (TENANT_BASE_DOMAIN, else from FRONTEND_BASE_URL)."""
    return getattr(settings, "TENANT_BASE_DOMAIN", "") or ""


def club_url(club) -> str:
    """The club's own frontend origin, or FRONTEND_BASE_URL as a fallback."""
    base = base_domain()
    sub = getattr(club, "subdomain", None) if club is not None else None
    if base and sub:
        scheme, _ = _frontend()
        return f"{scheme}://{sub}.{base}"
    return settings.FRONTEND_BASE_URL.rstrip("/")


def user_url(user) -> str:
    from core.models import StaffMembership

    m = StaffMembership.objects.select_related("club").filter(user=user).first()
    if m is None and getattr(user, "is_superuser", False):
        return admin_url()
    return club_url(m.club if m else None)


def admin_url() -> str:
    """SLAB Admin (admin.s-lab.cl), or FRONTEND_BASE_URL with no split."""
    base = base_domain()
    if base:
        scheme, _ = _frontend()
        return f"{scheme}://admin.{base}"
    return settings.FRONTEND_BASE_URL.rstrip("/")
