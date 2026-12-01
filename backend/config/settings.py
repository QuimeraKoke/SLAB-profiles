"""Django settings for SLAB backend."""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
)
environ.Env.read_env(BASE_DIR.parent / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me")
DEBUG = env("DEBUG", default=True)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["*"])

# --- Anthropic / LLM narrative (player Resumen PDF) ----------------------
# Used by dashboards.pdf.narrative to synthesize the "telling a story"
# sections (resumen, hallazgos, objetivos) of the per-player Resumen PDF.
# Optional: when the key is blank the PDF renders tables-only (no narrative).
# Player metric/clinical data is sent to the Anthropic API when enabled.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", default="claude-opus-4-8")
# Player readiness is a bounded JSON refinement over an already-computed
# deterministic score (fires per exam change, per player — the busiest LLM
# site). A cheap tier is plenty. Separate from ANTHROPIC_MODEL so it stays low.
# NOTE: the readiness call omits `thinking`/`effort` so this may point at a
# pre-4.6 tier (e.g. Haiku 4.5) that rejects those params.
READINESS_MODEL = env("READINESS_MODEL", default="claude-haiku-4-5-20251001")

# (Dedup is handled durably by dashboards.pdf.report_cache — content-addressed
# PDF snapshots in S3 keyed on a stable data + agent-config hash — so there's
# no narrative-level TTL cache to configure.)

# Per-call LLM cost telemetry → one INFO line per Anthropic call (see
# dashboards/llm_usage.py). Configured narrowly so it doesn't disturb the
# rest of the logging stack: only this logger is added, existing loggers keep
# their behavior (disable_existing_loggers=False), and it doesn't propagate.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "llm_usage_console": {"class": "logging.StreamHandler"},
    },
    "loggers": {
        "dashboards.llm_usage": {
            "handlers": ["llm_usage_console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

# Origins (scheme + host) that POSTing to /admin/ etc. are allowed to come
# from. Required when DEBUG=False and the browser hits a non-localhost
# domain — otherwise Django rejects the form with "CSRF verification failed".
# In Railway/prod set e.g.
#   CSRF_TRUSTED_ORIGINS=https://backend.up.railway.app,https://frontend.up.railway.app
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

# Railway / most PaaS terminate TLS at a proxy and forward HTTP internally.
# Without these two settings Django thinks every request is plain HTTP and
# treats secure-cookie / CSRF / redirect logic incorrectly.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "core",
    "exams",
    "dashboards",
    "events",
    "goals",
    "load_control",
    "kine_plan",
    "audit",
    "attachments",
    "api",
    "storages",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # Whitenoise serves /static/ files (Django Admin CSS/JS, etc.) from the
    # backend container directly — no nginx / S3 needed. Must be the first
    # entry after SecurityMiddleware per whitenoise docs.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Audit trail: resets who-is-acting per request and logs record views.
    "audit.access.AuditMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", default="slab"),
        "USER": env("POSTGRES_USER", default="slab"),
        "PASSWORD": env("POSTGRES_PASSWORD", default="slab"),
        "HOST": env("POSTGRES_HOST", default="postgres"),
        "PORT": env("POSTGRES_PORT", default="5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# 25 MB cap per upload.
FILE_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024

# --- S3 / MinIO storage ---
# `django-storages[s3]` routes Django's default file storage to S3-compatible
# endpoints.
#
# **Local dev** (docker-compose): `.env` sets AWS_S3_ENDPOINT_URL to
# http://minio:9000 + AWS_S3_PUBLIC_ENDPOINT_URL to http://localhost:9000
# + AWS_S3_ADDRESSING_STYLE=path so signed URLs reach the host's MinIO.
#
# **Real AWS S3** (Railway, prod): leave AWS_S3_ENDPOINT_URL,
# AWS_S3_PUBLIC_ENDPOINT_URL, and AWS_S3_ADDRESSING_STYLE unset (or empty).
# The defaults below coerce empty strings to None so boto3 picks the
# canonical AWS endpoint + virtual-host addressing automatically.
AWS_STORAGE_BUCKET_NAME = env("AWS_STORAGE_BUCKET_NAME", default="slab-attachments")
AWS_S3_REGION_NAME = env("AWS_S3_REGION_NAME", default="us-east-1")
AWS_S3_ENDPOINT_URL = env("AWS_S3_ENDPOINT_URL", default="") or None
AWS_ACCESS_KEY_ID = env("AWS_ACCESS_KEY_ID", default="")
AWS_SECRET_ACCESS_KEY = env("AWS_SECRET_ACCESS_KEY", default="")
# `auto` lets boto3 pick virtual-host (real AWS) or path (MinIO/R2) per
# endpoint. Override to "path" only when targeting an S3-compatible service
# that requires it.
AWS_S3_ADDRESSING_STYLE = env("AWS_S3_ADDRESSING_STYLE", default="auto")
AWS_S3_CUSTOM_DOMAIN = None
# Real AWS uses HTTPS; MinIO over HTTP only matters for local dev which
# overrides this in `.env`.
AWS_S3_URL_PROTOCOL = env("AWS_S3_URL_PROTOCOL", default="https:")
AWS_S3_SIGNATURE_VERSION = "s3v4"
AWS_DEFAULT_ACL = None  # don't ACL public — bucket policy is private
AWS_QUERYSTRING_AUTH = True
AWS_QUERYSTRING_EXPIRE = 300  # signed URLs valid for 5 min
AWS_S3_FILE_OVERWRITE = False

STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
    },
    "staticfiles": {
        # Whitenoise's compressed + hashed-filename storage: gzipped + per-file
        # hash in the name so far-future Cache-Control headers are safe. Run
        # `python manage.py collectstatic` to populate STATIC_ROOT first
        # (the Dockerfile build does this).
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# Public endpoint used when generating signed download URLs so the browser
# can reach the storage backend (not the Docker internal hostname). Real
# AWS / R2 / etc. don't need this — `_public_signed_get_url` falls back to
# the canonical endpoint when it's None.
AWS_S3_PUBLIC_ENDPOINT_URL = env(
    "AWS_S3_PUBLIC_ENDPOINT_URL", default=""
) or None

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:3000", "http://127.0.0.1:3000"],
)
CORS_ALLOW_CREDENTIALS = True

# --- AI privacy (dashboards/ai_privacy.py) ---
# Players/staff are replaced by codes (JUG-042) and RUT/e-mail/photos/birth
# dates removed before anything goes to the AI provider; names are put back
# into the answer. Leave on; off only to debug a prompt locally.
AI_PSEUDONYMIZE = env.bool("AI_PSEUDONYMIZE", default=True)

# --- Backups (audit.backup) ---
# Daily pg_dump → a private S3 bucket of its own, written with a put-only key
# (it cannot list or delete), so a leaked app key cannot erase the backups.
# Retention lives in the bucket's lifecycle rules, not here. Empty = off.
BACKUP_BUCKET = env("BACKUP_BUCKET", default="")
BACKUP_AWS_REGION = env("BACKUP_AWS_REGION", default="us-east-2")
BACKUP_AWS_ACCESS_KEY_ID = env("BACKUP_AWS_ACCESS_KEY_ID", default="")
BACKUP_AWS_SECRET_ACCESS_KEY = env("BACKUP_AWS_SECRET_ACCESS_KEY", default="")

# --- JWT ---
JWT_SECRET = env("JWT_SECRET", default=SECRET_KEY)
JWT_ALGORITHM = env("JWT_ALGORITHM", default="HS256")
JWT_LIFETIME_HOURS = env.int("JWT_LIFETIME_HOURS", default=12)

# --- Celery ---
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://redis:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://redis:6379/0")
# Local club time so Beat crontab hours mean local hours (e.g. the wellness
# sync's 08:00–12:00 window). Also shifts the existing 05:00/04:00 jobs to local.
CELERY_TIMEZONE = env("CELERY_TIMEZONE", default="America/Santiago")
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)

# --- Wellness Google-Sheet ingest (Check-IN form responses) ---
# The form's responses live in a Google Sheet read by a service account.
# Provide credentials EITHER as a file path (local/Docker, mounted key) OR as
# an env-var JSON blob — raw or base64 — for platforms without a file mount
# (Railway/Heroku). Blank both (or blank WELLNESS_SHEET_ID) ⇒ the sync no-ops.
GOOGLE_SHEETS_CREDENTIALS_FILE = env("GOOGLE_SHEETS_CREDENTIALS_FILE", default="")
GOOGLE_SHEETS_CREDENTIALS_JSON = env("GOOGLE_SHEETS_CREDENTIALS_JSON", default="")
WELLNESS_SHEET_ID = env("WELLNESS_SHEET_ID", default="")
WELLNESS_SHEET_WORKSHEET = env("WELLNESS_SHEET_WORKSHEET", default="Respuestas de formulario 1")
WELLNESS_CLUB = env("WELLNESS_CLUB", default="Universidad de Chile")
WELLNESS_CATEGORY = env("WELLNESS_CATEGORY", default="Primer Equipo")

# Formativo: the club's two live Google Sheets (GPS + physical evaluations).
# Same service account as the wellness form. Blank either id ⇒ that half of the
# sync no-ops, so the schedule is safe to ship before the club shares a
# document.
FORMATIVO_GPS_SHEET_ID = env("FORMATIVO_GPS_SHEET_ID", default="")
# The club's jump-control sheets (one Google Sheet per team, U11…U20),
# comma-separated ids. Read by `import_formativo_saltos`.
# Default ids (U20, U18, U16, U15, U14, U13, U12, U11) for the same reason as
# the weigh-in and kine sheets below: not secrets, and a sync that needs an env
# var on three services to stop being a silent no-op stays unsynced. Synced
# hourly by `exams.tasks.sync_formativo_saltos`. Blank the variable to disable.
FORMATIVO_SALTOS_SHEET_IDS = [x.strip() for x in env(
    "FORMATIVO_SALTOS_SHEET_IDS",
    default=",".join([
        "1x9s8E6CsWm2sbrghRoaBxMXBjD7hrlVxO5gGkMSB3Ac",   # U20
        "1fybKplQoy4hdz2tNR-rs2g6mGWYV-9A3wYWiSZu6yZQ",   # U18
        "1Tv2BV-4rQv52_kBaaEDYxx3K1pcZNhrAQG8vgEEckNA",   # U16
        "1QTePnSz0706u_DLtwhhJc9ar_jbst57TaAUA-j6F-w4",   # U15
        "1MQiUfQJiI8c7pZ9zHKG-9LdsNnTOM8zQg0x3yXtybhI",   # U14
        "1KZTuy_Hvp69DrGyO00N5U8FXEUApAfSxg4T3wdu4YXQ",   # U13
        "14QMhp_M0K4DFIs99-bYsHVUqJD2ok69lRc2e9zX1zj8",   # U12
        "1-Hea7xmxioqQV4_6qSmVhUsog6go4alXzzYguJCdbvc",   # U11
    ]),
).split(",") if x.strip()]
FORMATIVO_EVAL_SHEET_ID = env("FORMATIVO_EVAL_SHEET_ID", default="")
FORMATIVO_CLUB = env("FORMATIVO_CLUB", default="Universidad de Chile")

# First team's daily weigh-in (nutrition staff's sheet, tab "Registro peso
# diario") → peso_talla. The id has a default on purpose: it is not a secret,
# and a sync that needs an env var on three Railway services to stop being a
# silent no-op is how the formativo sheets went unsynced. Blank it to disable.
PESO_DIARIO_SHEET_ID = env("PESO_DIARIO_SHEET_ID",
                           default="1I27xvuHdPt82DT1ts4CNoVQxhDBPTdZiT-JYets0Xqc")
PESO_DIARIO_CLUB = env("PESO_DIARIO_CLUB", default="Universidad de Chile")

# Formativo's anthropometry summary ("COMPOSICIÓN CORPORAL POWER BI", one tab
# per category) → pentacompartimental. Default id for the same reason as the
# weigh-in. Blank it to disable.
COMPOSICION_FORMATIVO_SHEET_ID = env("COMPOSICION_FORMATIVO_SHEET_ID",
                                     default="1yuloU-oN3RUmdAi8Fqv8gdy4XJ1uDx6bY3NPf_y8n9U")

# Formativo physios' log (tab "f") → Kinesiología's "Notas diarias". Default id
# for the same reason as the weigh-in: not a secret, and a sync that needs env
# vars on three services to stop being a silent no-op stays unsynced. Blank it
# to disable.
KINE_FORMATIVO_SHEET_ID = env("KINE_FORMATIVO_SHEET_ID",
                              default="1Y-ETmLM04MuNXH9TjS4HXz6AqpT8qCh8OKyeEkI9wEc")

# Wellness del formativo: OCHO documentos, uno por categoría, cada uno con sus
# hojas `CHECK IN` y `CHECK OUT`. Van como lista separada por comas en una sola
# variable en vez de ocho: la cantidad cambia cuando el club abre o cierra una
# categoría, y agregar una variable de entorno por temporada es una migración
# de infraestructura para un dato que es una lista.
FORMATIVO_WELLNESS_SHEET_IDS = [
    s.strip() for s in env("FORMATIVO_WELLNESS_SHEET_IDS", default="").split(",")
    if s.strip()
]

# --- Email ---
# Default in dev: print emails to stdout. Set EMAIL_BACKEND to
# 'django.core.mail.backends.smtp.EmailBackend' (or AWS SES, SendGrid, etc.)
# in production via env vars.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env(
    "DEFAULT_FROM_EMAIL", default="alerts@s-lab.cl",
)

# Mailgun (HTTP API). Setting MAILGUN_API_KEY is all it takes to send for real:
# it switches the backend and the sender over, overriding EMAIL_BACKEND /
# DEFAULT_FROM_EMAIL (prod had those set to the console and a placeholder).
# s-lab.cl is in Mailgun's US region — hence api.mailgun.net, not api.eu.
MAILGUN_API_KEY = env("MAILGUN_API_KEY", default="")
MAILGUN_DOMAIN = env("MAILGUN_DOMAIN", default="s-lab.cl")
MAILGUN_API_BASE = env("MAILGUN_API_BASE", default="https://api.mailgun.net")
EMAIL_REPLY_TO = env("MAIL_REPLY_TO", default="contacto@s-lab.cl")
if MAILGUN_API_KEY:
    EMAIL_BACKEND = "core.mail.MailgunBackend"
    DEFAULT_FROM_EMAIL = env("MAIL_FROM", default="SLAB <no-reply@s-lab.cl>")

# One email per alert to everyone who can see the player is ~38 alerts a day ×
# up to 20 staff (measured 2026-11-12): off until it becomes a daily digest.
ALERT_EMAILS_ENABLED = env.bool("ALERT_EMAILS_ENABLED", default=False)

# Frontend origin used to build "open in app" links in alert emails.
FRONTEND_BASE_URL = env(
    "FRONTEND_BASE_URL", default="http://localhost:3000",
)


def _tenant_base(frontend_url: str) -> str:
    """FRONTEND_BASE_URL without its club label: https://uchile.s-lab.cl →
    s-lab.cl. '' when it has no club label (local dev: no tenant split)."""
    from urllib.parse import urlsplit

    host, _, port = urlsplit(frontend_url).netloc.partition(":")
    labels = host.split(".")
    if len(labels) < 3 or host.replace(".", "").isdigit():
        return ""
    return ".".join(labels[1:]) + (f":{port}" if port else "")


# Each club lives on <Club.subdomain>.<TENANT_BASE_DOMAIN> (core.tenancy).
# Empty = derived from FRONTEND_BASE_URL; with neither, no tenant split.
TENANT_BASE_DOMAIN = (
    env("TENANT_BASE_DOMAIN", default="").strip().lower().strip(".")
    or _tenant_base(FRONTEND_BASE_URL)
)

# Every club host is a valid origin without listing it (the wildcard DNS +
# Railway domain make any <club>.s-lab.cl reachable).
if TENANT_BASE_DOMAIN:
    import re as _re
    from urllib.parse import urlsplit as _urlsplit

    _scheme = _urlsplit(FRONTEND_BASE_URL).scheme or "https"
    CORS_ALLOWED_ORIGIN_REGEXES = [
        rf"^{_re.escape(_scheme)}://[a-z0-9-]+\.{_re.escape(TENANT_BASE_DOMAIN)}$",
    ]

# The frontend tells the API which club host it is on (api.auth).
from corsheaders.defaults import default_headers as _cors_default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*_cors_default_headers, "x-slab-club")

# "Olvidé mi contraseña" links (core.account) stop working after an hour —
# and after one use, since the token hashes the current password.
PASSWORD_RESET_TIMEOUT = 60 * 60

# --- API-Football v3 integration ---
# Native API endpoint (NOT the RapidAPI gateway) — auth via the
# `x-apisports-key` header. Leave the key empty in environments that
# shouldn't talk to the upstream (CI, fresh local dev); the integration
# code treats empty as "disabled" and the sync tasks become no-ops.
API_FOOTBALL_KEY = env("API_FOOTBALL_KEY", default="")
API_FOOTBALL_BASE_URL = env(
    "API_FOOTBALL_BASE_URL",
    default="https://v3.football.api-sports.io",
)

# --- VALD Hub integration (ForceDecks / ForceFrame / NordBord) ---
# OAuth2 client-credentials. These are the DEFAULT credentials; a club can
# override client_id/secret/region/tenant per-club in its ValdIntegration row.
# Blank creds ⇒ the sync no-ops for clubs without a per-club override.
VALD_CLIENT_ID = env("VALD_CLIENT_ID", default="")
VALD_CLIENT_SECRET = env("VALD_CLIENT_SECRET", default="")
VALD_DEFAULT_REGION = env("VALD_DEFAULT_REGION", default="use")  # use | euw | aue
VALD_TOKEN_URL = env("VALD_TOKEN_URL", default="https://auth.prd.vald.com/oauth/token")
VALD_AUDIENCE = env("VALD_AUDIENCE", default="vald-api-external")
