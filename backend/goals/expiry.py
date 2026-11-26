"""Caducidad de alertas: la mayoría dura 2 días desde que aparece.

Pedido del cuerpo médico de U. de Chile (2026-11): las alertas quedaban
semanas en pantalla aunque ya no fueran contingentes. Regla: con N días, una
alerta que (re)dispara el día D se ve D … D+N-1 y el día D+N se resuelve sola.
Con N = 2: "si hoy hay alerta, mañana es el último día en que aparece".

Si la condición se repite mientras sigue activa (otra CK alta), `_upsert_alert`
refresca `last_fired_at` y el plazo se reinicia; si ya caducó, se crea una
alerta nueva. El día se cuenta en hora del club (core.localtime), no en UTC.

Cuánto dura cada una:

* Reglas de umbral (CK, wellness…): `AlertRule.expires_after_days`.
* Molestia, ACWR y carga GPS (no tienen regla): por categoría, en
  `Category.load_config["alert_expiry"]` = {"molestia": n, "acwr": n,
  "training_load": n}.
* En todas: vacío = 2 días, 0 = no caduca.
* Fuera de esta regla: WADA (sigue con su política de 30 días en
  `expire_stale_alerts`), objetivos y alertas manuales — siguen vigentes hasta
  que alguien las cierre.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.utils import timezone

from core.localtime import local_date

DEFAULT_DAYS = 2

# Fuentes sin regla cuyo plazo se configura por categoría. Clave = la usada en
# `load_config["alert_expiry"]` y en la API.
CATEGORY_SOURCES = {
    "molestia": "Molestia (check-in)",
    "acwr": "ACWR (agudo:crónico)",
    "training_load": "Carga de entrenamiento (GPS)",
}


def category_expiry(category) -> dict[str, int]:
    """Plazo por fuente para una categoría (con los defaults resueltos)."""
    raw = ((getattr(category, "load_config", None) or {}).get("alert_expiry") or {})
    out = {}
    for k in CATEGORY_SOURCES:
        v = raw.get(k)
        out[k] = DEFAULT_DAYS if v is None else int(v)
    return out


def rule_days(rule) -> int:
    v = getattr(rule, "expires_after_days", None)
    return DEFAULT_DAYS if v is None else int(v)


def is_expired(alert, days: int, today: date) -> bool:
    if days <= 0:
        return False
    anchor = alert.last_fired_at or alert.fired_at
    return today >= local_date(anchor) + timedelta(days=days)


def expire_by_age(today: date | None = None) -> dict:
    """Resuelve las alertas activas cuyo plazo venció. Corre a diario."""
    from goals.models import Alert, AlertRule, AlertSource, AlertStatus

    today = today or local_date(timezone.now())
    out = {"threshold": 0, "molestia": 0, "acwr": 0, "training_load": 0}

    active = list(Alert.objects.filter(
        status=AlertStatus.ACTIVE,
        source_type__in=[AlertSource.THRESHOLD, AlertSource.MOLESTIA,
                         AlertSource.ACWR, AlertSource.TRAINING_LOAD],
    ).select_related("player__category"))

    rules = {r.id: r for r in AlertRule.objects.filter(
        id__in={a.source_id for a in active if a.source_type == AlertSource.THRESHOLD})}
    per_cat: dict = {}

    expired = []
    for a in active:
        if a.source_type == AlertSource.THRESHOLD:
            rule = rules.get(a.source_id)
            days = rule_days(rule) if rule else DEFAULT_DAYS
            key = "threshold"
        else:
            key = a.source_type
            cat = a.player.category
            if cat is None:
                days = DEFAULT_DAYS
            else:
                if cat.pk not in per_cat:
                    per_cat[cat.pk] = category_expiry(cat)
                days = per_cat[cat.pk][key]
        if is_expired(a, days, today):
            expired.append(a.pk)
            out[key] += 1

    if expired:
        Alert.objects.filter(pk__in=expired).update(status=AlertStatus.RESOLVED)
    return out
