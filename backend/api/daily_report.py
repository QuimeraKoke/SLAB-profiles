"""Daily ("la Daily") — morning planning-meeting aggregation.

One read that assembles the 8 AM cross-department meeting view, in the
order the staff actually runs the meeting:

1. **Lesionados** — every player not training with the group (injured /
   recovery / reintegration), with diagnosis, days out, stage, expected
   return, and GPS load vs. their habitual week.
2. **Alertas** — available players with active alerts (critical first).
3. The rest of the squad is the *anexo* (frontend reuses `/roster`).

Plus the meeting's own output: per-player **notes** tagged by department
("la pauta del día"), stored in `core.DailyNote`.

Everything returned here is JSON-serializable (dates → isoformat).
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, timedelta
from typing import Any

from django.utils import timezone

from api.scoping import players_in_category
from core.models import DailyNote, Player
from exams.injury_metrics import fuller
from exams.episode_lifecycle import stage_label as _stage_label
from exams.models import Episode
from goals.models import Alert, AlertStatus

_STATUS_LABEL = {
    Player.STATUS_INJURED: "Lesionado",
    Player.STATUS_RECOVERY: "Recuperación",
    Player.STATUS_REINTEGRATION: "Return to Train",
    Player.STATUS_AVAILABLE: "Disponible",
}
_STAGE_LABEL = {
    "injured": "Lesionado",
    "recovery": "Recuperación",
    "reintegration": "Return to Train",
    "closed": "Return to Play",
}
# Meeting order: worst first.
_STAGE_RANK = {"injured": 0, "recovery": 1, "reintegration": 2}

# GPS metrics compared "hoy vs. cuando estaba OK" on the lesionado cards.
# Per-session values from the training-type GPS templates (matches excluded —
# a rehabbing player's sessions are compared against his habitual trainings).
# `fields` maps template slug → result_data keys summed per session.
_GPS_TRAIN_SLUGS = ("gps_sesion",)
_MATCH_TIPOS = {"partido", "amistoso"}
_GPS_COMPARE = [
    {"key": "tot_dist", "label": "Distancia total", "unit": "m", "agg": "mean",
     "fields": {"gps_sesion": ["tot_dist"]}},
    {"key": "mpm", "label": "Ritmo", "unit": "m/min", "agg": "mean",
     "fields": {"gps_sesion": ["mpm"]}},
    {"key": "hsr", "label": "HSR", "unit": "m", "agg": "mean",
     "fields": {"gps_sesion": ["hsr"]}},
    {"key": "sprint", "label": "Sprint", "unit": "m", "agg": "mean",
     "fields": {"gps_sesion": ["sprint_dist"]}},
    {"key": "acc_dec", "label": "Acel + Desacel", "unit": "n", "agg": "mean",
     "fields": {"gps_sesion": ["acc_dec"]}},
    {"key": "max_vel", "label": "Vel. máxima", "unit": "km/h", "agg": "max",
     "fields": {"gps_sesion": ["max_vel"]}},
]
_BASELINE_DAYS = 56   # "cuando estaba OK": the 8 weeks before the injury
_CURRENT_DAYS = 7     # "cómo viene ahora": the last week of work


def parse_date(raw: str) -> date_cls:
    """Meeting date from the `?date=` param; today (local) when absent/bad."""
    try:
        return date_cls.fromisoformat(raw)
    except (TypeError, ValueError):
        return timezone.localdate()


def build_daily_report(category, target_date: date_cls, user) -> dict:
    now = timezone.now()
    # `players_in_category`, not a plain `category=` filter: this is the squad
    # the staff WORKS WITH, and a called-up player trains here — his alerts, his
    # kine plan and his notes belong in this meeting. The plain filter excludes
    # call-ups by construction (see api.scoping), which with loans at 26% of
    # youth appearances could silently drop a quarter of some squads from the
    # morning meeting.
    players = list(
        players_in_category(category)
        .filter(is_active=True)
        .select_related("position")
        .order_by("last_name", "first_name")
    )
    pids = [p.id for p in players]

    alerts = list(
        Alert.objects.filter(player_id__in=pids, status=AlertStatus.ACTIVE)
        .order_by("-severity", "-last_fired_at")
    )
    alerts_by_player: dict[Any, list] = {}
    for a in alerts:
        alerts_by_player.setdefault(a.player_id, []).append(a)

    from api.roster import _player_acwr
    acwr = _player_acwr(category, pids, with_detail=True)
    wellness = _latest_wellness(category, pids)
    responded_ids = _responded_on(category, pids, target_date)
    notes_by_player, note_rows = _notes(category, target_date, user)
    plans_map = plans_by_player(category, target_date, user=user)

    out_players = [p for p in players if p.status != Player.STATUS_AVAILABLE]
    episodes = _open_episodes({p.id for p in out_players})
    gps_compare = _gps_compare(category, out_players, episodes, now)

    lesionados = [
        _lesionado(p, episodes.get(p.id), acwr.get(p.id), wellness.get(p.id),
                   alerts_by_player.get(p.id, []), notes_by_player.get(p.id, []),
                   gps_compare.get(p.id), target_date)
        for p in out_players
    ]
    lesionados.sort(key=lambda r: (
        _STAGE_RANK.get((r["episode"] or {}).get("stage"), 9),
        -(r["episode"] or {}).get("days_out", 0) if r["episode"] else 0,
        r["name"],
    ))

    alertas = _alert_rows(players, alerts_by_player)

    return {
        "date": target_date.isoformat(),
        "generated_at": now.isoformat(),
        "category": category.name,
        "kpis": _kpis(players, alerts, responded_ids, target_date),
        **_wellness_roles_block(category, players, pids, target_date),
        "lesionados": lesionados,
        "alertas": alertas,
        "kine": _kine_entries(category, target_date),
        "notes": note_rows,
        "plans": {str(pid): rows for pid, rows in plans_map.items()},
        "last_daily": _last_daily(category, pids, target_date),
        "players": [
            {"id": str(p.id), "name": f"{p.first_name} {p.last_name}".strip()}
            for p in players
        ],
        "departments": [
            {"id": str(d.id), "name": d.name, "slug": d.slug}
            for d in category.departments.all().order_by("name")
        ],
    }


# ─── Sections ─────────────────────────────────────────────────────────


def _kpis(players, alerts, responded_ids, target_date) -> dict:
    by_status: dict[str, int] = {}
    for p in players:
        by_status[p.status] = by_status.get(p.status, 0) + 1
    sev = {"critical": 0, "warning": 0}
    for a in alerts:
        if a.severity in sev:
            sev[a.severity] += 1
    # `responded_ids`: players who checked in ON `target_date` (not their
    # latest check-in) — so navigating to a past day shows who responded THAT day.
    no_respondieron = [
        {
            "player_id": str(p.id),
            "name": f"{p.first_name} {p.last_name}".strip(),
            "position": p.position.abbreviation if p.position else None,
            "injured": p.status != Player.STATUS_AVAILABLE,
        }
        for p in players if p.id not in responded_ids
    ]
    return {
        "disponibles": {
            "n": by_status.get(Player.STATUS_AVAILABLE, 0),
            "total": len(players),
        },
        "no_disponibles": {
            "n": len(players) - by_status.get(Player.STATUS_AVAILABLE, 0),
            "breakdown": [
                {"label": "lesionados", "n": by_status.get(Player.STATUS_INJURED, 0), "tone": "crit"},
                {"label": "recuperación", "n": by_status.get(Player.STATUS_RECOVERY, 0), "tone": "warn"},
                {"label": "return to train", "n": by_status.get(Player.STATUS_REINTEGRATION, 0), "tone": "info"},
            ],
        },
        "alertas": {"critical": sev["critical"], "warning": sev["warning"]},
        "wellness_hoy": {
            "n": len(responded_ids),
            "expected": len(players),
            "no_respondieron": no_respondieron,
        },
    }



def _lesionado(p, episode, acwr_meta, wellness, player_alerts, player_notes,
               gps_compare, target_date) -> dict:
    ep = None
    if episode is not None:
        data = episode["latest_data"]
        started = timezone.localtime(episode["started_at"]).date()
        # El inicio del episodio YA es el día de la lesión (injury_start /
        # reparar_inicio_lesiones) y se corrige a mano en la ficha; leer
        # `diagnosed_at` aquí ignoraría esa corrección.
        diagnosed = started
        expected = _to_date(data.get("expected_return_date"))
        # Real availability date ('disponible para citar') wins over the
        # per-result forecast. Days-out freezes once the player is available
        # (or the episode closes); otherwise it counts to target_date.
        avail_dt = episode.get("available_at")
        available = timezone.localtime(avail_dt).date() if avail_dt else None
        ended_dt = episode.get("ended_at")
        ended = timezone.localtime(ended_dt).date() if ended_dt else None
        end_anchor = available or ended or target_date
        ep = {
            "id": str(episode["id"]),
            "template_slug": episode["template_slug"],
            "title": episode["title"] or episode["template_name"],
            "stage": episode["stage"],
            "stage_label": episode.get("stage_label") or episode["stage"] or "—",
            # Fuller sobre los días fuera (provisoria mientras siga fuera).
            "severity": fuller(max(0, (end_anchor - diagnosed).days)),
            "body_part": data.get("body_part") or None,
            "diagnosed_at": diagnosed.isoformat(),
            "days_out": max(0, (end_anchor - diagnosed).days),
            "available_at": available.isoformat() if available else None,
            "expected_return": expected.isoformat() if expected else None,
            "days_to_return": (
                None if available else ((expected - target_date).days if expected else None)
            ),
            "plan": (data.get("notes") or "").strip() or None,
            # Lesión abierta sin actualizar hace más de INJURY_STALE_DAYS: "¿sigue lesionado?"
            "stale_days": episode.get("stale_days"),
            "last_update": episode["last_update"].isoformat() if episode.get("last_update") else None,
        }

    load = None
    if acwr_meta:
        chronic = acwr_meta.get("chronic_week_km") or 0
        acute = acwr_meta.get("acute_km") or 0
        load = {
            **acwr_meta,
            # "está al 30% de lo que hace habitualmente" — this week's
            # volume vs. his typical (28d) week.
            "pct_habitual": round(acute / chronic * 100) if chronic else None,
        }

    return {
        "player_id": str(p.id),
        "name": f"{p.first_name} {p.last_name}".strip(),
        "initials": _initials(p),
        "photo": p.photo_src,
        "position": p.position.name if p.position else "—",
        "status": p.status,
        "status_label": _STATUS_LABEL.get(p.status, p.status),
        "episode": ep,
        "load": load,
        "gps_compare": gps_compare,
        "wellness": wellness,
        "alerts": [
            {"id": str(a.id), "severity": a.severity, "message": a.message}
            for a in player_alerts[:3]
        ],
        "notes": player_notes,
    }


def serialize_kine(e) -> dict:
    """A kinesiology daily-tracking row (the 'Plan kinésico' table)."""
    return {
        "id": str(e.id),
        "player_id": str(e.player_id),
        "player_name": f"{e.player.first_name} {e.player.last_name}".strip(),
        "clinica": e.clinica,
        "gimnasio": e.gimnasio,
        "cancha": e.cancha,
        "objetivo": e.objetivo,
        "kinesiologo": e.kinesiologo,
    }


def _kine_entries(category, target_date) -> list[dict]:
    # `players_in_category` as a subquery, not `player__category`: a called-up
    # player trains with this squad, so his kine plan and his notes belong in
    # this meeting. Same reasoning for every note query below — the plain filter
    # is the COUNTING scope (api.scoping), and this view is operational.
    from core.models import KineDailyEntry
    entries = (
        KineDailyEntry.objects
        .filter(date=target_date, player__in=players_in_category(category))
        .select_related("player")
        .order_by("player__last_name", "player__first_name")
    )
    return [serialize_kine(e) for e in entries]


def _alert_rows(players, alerts_by_player) -> list[dict]:
    """Available players with active alerts — the 'después vemos alertas'
    part of the meeting. Non-available players surface in `lesionados`."""
    rows = []
    for p in players:
        if p.status != Player.STATUS_AVAILABLE:
            continue
        player_alerts = alerts_by_player.get(p.id)
        if not player_alerts:
            continue
        rows.append({
            "player_id": str(p.id),
            "name": f"{p.first_name} {p.last_name}".strip(),
            "initials": _initials(p),
            "worst": player_alerts[0].severity,
            "alerts": [
                {
                    # The id lets the meeting dismiss it in place ("Descartar").
                    "id": str(a.id),
                    "severity": a.severity,
                    "message": a.message,
                    "source_type": a.source_type,
                    "fired_at": a.last_fired_at.isoformat() if a.last_fired_at else None,
                }
                for a in player_alerts
            ],
        })
    sev_rank = {"critical": 0, "warning": 1, "info": 2}
    rows.sort(key=lambda r: (sev_rank.get(r["worst"], 9), r["name"]))
    return rows


# ─── Data helpers ─────────────────────────────────────────────────────


def _gps_compare(category, out_players, episodes, now) -> dict:
    """Per lesionado: training-GPS per-session values, current week vs. the
    healthy baseline (the {_BASELINE_DAYS}d before the injury). This is the
    "está al 30% de lo que hace habitualmente" chart of the meeting.

    {player_id: {"metrics": [{key,label,unit,current,baseline,pct,
                              sessions_current,sessions_baseline}], ...}}
    """
    from exams.models import ExamResult, ExamTemplate

    if not out_players:
        return {}
    templates = {
        t.id: t.slug
        for t in ExamTemplate.objects.filter(
            slug__in=_GPS_TRAIN_SLUGS, applicable_categories=category,
        )
    }
    if not templates:
        return {}

    # Injury date per player (falls back to 28d ago when there's no episode,
    # so "baseline" still means "before the current problem").
    injured_at: dict[Any, Any] = {}
    for p in out_players:
        e = episodes.get(p.id)
        if e is not None:
            injured_at[p.id] = timezone.localtime(e["started_at"]).date()  # = día de la lesión
        else:
            injured_at[p.id] = (now - timedelta(days=28)).date()

    earliest = min(injured_at.values()) - timedelta(days=_BASELINE_DAYS)
    rows = ExamResult.objects.filter(
        player_id__in=list(injured_at), template_id__in=list(templates),
        recorded_at__date__gte=earliest,
    ).values_list("player_id", "template_id", "recorded_at", "result_data")

    # Group each player's training sessions as (day, slug, data).
    sessions: dict[Any, list] = {pid: [] for pid in injured_at}
    for pid, tid, recorded_at, data in rows:
        slug = templates.get(tid)
        data = data or {}
        if slug == "gps_sesion" and (data.get("tipo_sesion") in _MATCH_TIPOS):
            continue  # trainings only — matches aren't a rehab comparable
        sessions[pid].append((timezone.localtime(recorded_at).date(), slug, data))

    def _agg(values, how):
        if not values:
            return None
        return max(values) if how == "max" else sum(values) / len(values)

    out = {}
    for pid, items in sessions.items():
        inj = injured_at[pid]
        # Baseline = the healthy weeks before the injury. Current = the last
        # _CURRENT_DAYS of *post-injury* work, anchored at the player's most
        # recent session (robust to stale uploads — "his latest week of work").
        post = [s for s in items if s[0] >= inj]
        anchor = max((s[0] for s in post), default=None)
        current_from = anchor - timedelta(days=_CURRENT_DAYS - 1) if anchor else None

        windows: dict[str, dict] = {"baseline": {}, "current": {}}
        for day, slug, data in items:
            if inj - timedelta(days=_BASELINE_DAYS) <= day < inj:
                window = "baseline"
            elif current_from and day >= current_from:
                window = "current"
            else:
                continue
            for spec in _GPS_COMPARE:
                keys = spec["fields"].get(slug) or []
                vals = [v for v in (_coerce(data.get(k)) for k in keys) if v is not None]
                if vals:
                    windows[window].setdefault(spec["key"], []).append(sum(vals))

        metrics = []
        for spec in _GPS_COMPARE:
            base_vals = windows["baseline"].get(spec["key"], [])
            cur_vals = windows["current"].get(spec["key"], [])
            baseline = _agg(base_vals, spec["agg"])
            current = _agg(cur_vals, spec["agg"])
            if baseline is None and current is None:
                continue
            metrics.append({
                "key": spec["key"],
                "label": spec["label"],
                "unit": spec["unit"],
                "current": round(current, 1) if current is not None else None,
                "baseline": round(baseline, 1) if baseline is not None else None,
                "pct": (
                    round(current / baseline * 100)
                    if (current is not None and baseline) else None
                ),
                "sessions_current": len(cur_vals),
                "sessions_baseline": len(base_vals),
            })
        if metrics:
            out[pid] = {
                "baseline_days": _BASELINE_DAYS,
                "current_days": _CURRENT_DAYS,
                "injured_at": inj.isoformat(),
                "current_to": anchor.isoformat() if anchor else None,
                "metrics": metrics,
            }
    return out


def _open_episodes(player_ids: set) -> dict:
    """Most relevant open episode per non-available player: prefer the
    `lesiones` template, then most recent. Includes the latest linked
    result's data (diagnosis / stage / expected return live there)."""
    from exams.models import ExamResult

    episodes = list(
        Episode.objects.filter(player_id__in=player_ids, status=Episode.STATUS_OPEN)
        .select_related("template")
        .order_by("-started_at")
    )
    chosen: dict[Any, Episode] = {}
    for e in episodes:
        cur = chosen.get(e.player_id)
        if cur is None or (e.template.slug == "lesiones" and cur.template.slug != "lesiones"):
            chosen[e.player_id] = e

    latest_data: dict[Any, dict] = {}
    for r in (
        ExamResult.objects.filter(episode_id__in=[e.id for e in chosen.values()])
        .order_by("episode_id", "-recorded_at")
        .values_list("episode_id", "result_data")
    ):
        latest_data.setdefault(r[0], r[1] or {})

    from exams.injury_metrics import last_updates, staleness

    updated = last_updates([e.id for e in chosen.values()])
    return {
        pid: {
            "id": e.id,
            "last_update": updated.get(e.id),
            "stale_days": staleness(updated.get(e.id)) if e.template.slug == "lesiones" else None,
            "template_slug": e.template.slug or "",
            "template_name": e.template.name,
            "title": e.title,
            "stage": e.stage,
            "stage_label": _stage_label(e.template, e.stage),
            "started_at": e.started_at,
            "available_at": e.available_at,
            "ended_at": e.ended_at,
            "latest_data": latest_data.get(e.id, {}),
        }
        for pid, e in chosen.items()
    }


def _latest_wellness(category, pids) -> dict:
    """{player_id: {"score", "date"} | None} from the latest check-in."""
    from api import wellness as w

    latest = w.recent_by_player(category, pids, limit=1, with_dates=True)
    out = {}
    for pid, items in latest.items():
        if not items:
            continue
        rec, data = items[0]
        # `score_for` resolves items, maxima and inverted flags together: the
        # Formativo fills a different form than Primer Equipo, and a caller
        # that gets the item list right but the inverted set wrong produces a
        # score that is exactly backwards.
        s = w.score_for(category, data)
        if s is not None:
            out[pid] = {"score": s, "date": timezone.localtime(rec).date().isoformat()}
    return out


def _wellness_roles_block(category, players, pids, target_date) -> dict:
    """`wellness_roles`, plus the Check-OUT counterpart of `wellness_hoy`
    for the categories that have one.

    Only the Formativo fills a post-session form, so the key is absent for
    every other category and the front end renders nothing at all — an empty
    "Check-OUT 0/25" would read as a compliance failure rather than as a form
    that squad never had.

    ⚠️ The date is NOT `target_date`. Measured over the club's 49.573
    check-outs, they arrive between 11:00 and 18:00 (peak 17–18) against the
    check-in's 07–09; almost none before 10. The Daily is an 8 AM meeting, so
    "who is missing today's check-out" would list the whole squad every single
    morning — the session has not happened yet. What the staff actually asks at
    that hour is who never closed the LAST session.

    So the block self-calibrates to the most recent day with any check-out
    activity on or before the viewed date, and reports that date so the screen
    can name it. Same trick `build_adherence` uses for its denominator, and it
    behaves correctly when navigating to a past meeting day: that day if it had
    a session, the one before it otherwise.
    """
    from api import wellness as w

    roles = w.roles_for(category)
    out: dict = {"wellness_roles": roles}
    if w.ROLE_CHECKOUT not in roles:
        return out

    dia = _ultimo_dia_con_actividad(category, pids, target_date,
                                    role=w.ROLE_CHECKOUT)
    hechos = (_responded_on(category, pids, dia, role=w.ROLE_CHECKOUT)
              if dia else set())
    out["checkout_hoy"] = {
        "date": dia.isoformat() if dia else None,
        "is_target_date": dia == target_date if dia else False,
        "n": len(hechos),
        "expected": len(players),
        "no_respondieron": [
            {
                "player_id": str(p.id),
                "name": f"{p.first_name} {p.last_name}".strip(),
                "position": p.position.abbreviation if p.position else None,
                "injured": p.status != Player.STATUS_AVAILABLE,
            }
            for p in players if p.id not in hechos
        ] if dia else [],
    }
    return out


def _ultimo_dia_con_actividad(category, pids, target_date, role=None):
    """Most recent local date ≤ `target_date` with any response, or None.

    Looks back a bounded window rather than scanning the whole history: two
    weeks covers a normal break, and without the bound a category that stopped
    filling the form a year ago would surface a year-old list as if it were
    the last session.
    """
    from datetime import timedelta

    from api import wellness as w
    from exams.models import ExamResult

    tids = [t.id for t in w.templates_for(category, role=role or w.ROLE_CHECKIN)]
    if not tids or not pids:
        return None
    recientes = (
        ExamResult.objects.filter(
            player_id__in=pids, template_id__in=tids,
            recorded_at__date__lte=target_date,
            recorded_at__date__gte=target_date - timedelta(days=14),
        )
        .order_by("-recorded_at")
        .values_list("recorded_at", flat=True)[:1]
    )
    for rec in recientes:
        return timezone.localtime(rec).date()
    return None


def _responded_on(category, pids, target_date, role=None) -> set:
    """Set of player_ids with a check-in recorded ON `target_date`. Unlike
    `_latest_wellness` (latest per player), this is date-scoped so the "no
    respondieron" list is correct when navigating to a past meeting day."""
    from api import wellness as w
    from exams.models import ExamResult

    # Whichever template this category declares for the role — the Formativo's
    # check-in is `checkin_formativo`, not `checkin_fisico`, and it also has a
    # post-session check-out that Primer Equipo does not fill.
    tids = [t.id for t in w.templates_for(category, role=role or w.ROLE_CHECKIN)]
    if not tids:
        return set()
    return set(
        ExamResult.objects.filter(
            player_id__in=pids, template_id__in=tids, recorded_at__date=target_date,
        ).values_list("player_id", flat=True)
    )


def _last_daily(category, pids, target_date) -> dict | None:
    """Compact recap of the most recent day BEFORE `target_date` that actually
    had a daily — i.e. some pauta note or kine entry was logged. `None` if there
    is no prior daily. Not necessarily yesterday; the last one that happened."""
    from core.models import KineDailyEntry

    note_dates = set(
        DailyNote.objects.filter(
            player__in=players_in_category(category), kind=DailyNote.KIND_PAUTA, date__lt=target_date,
        ).values_list("date", flat=True)
    )
    from kine_plan.models import KineTask

    kine_dates = set(
        KineDailyEntry.objects.filter(
            player__in=players_in_category(category), date__lt=target_date,
        ).values_list("date", flat=True)
    ) | set(  # planificación kinésica (reemplaza al Plan kinésico de texto libre)
        KineTask.objects.filter(week__category=category, date__lt=target_date).values_list("date", flat=True)
    )
    dates = note_dates | kine_dates
    if not dates:
        return None
    d = max(dates)
    return {
        "date": d.isoformat(),
        "notes": DailyNote.objects.filter(
            player__in=players_in_category(category), kind=DailyNote.KIND_PAUTA, date=d,
        ).count(),
        "kine": KineDailyEntry.objects.filter(
            player__in=players_in_category(category), date=d,
        ).count() + KineTask.objects.filter(week__category=category, date=d).values("player_id").distinct().count(),
        "wellness_responded": len(_responded_on(category, pids, d)),
        "wellness_expected": len(pids),
    }


def _notes(category, target_date, user) -> tuple[dict, list]:
    """Meeting notes for the date: ({player_id: [note, ...]}, flat list)."""
    notes = list(
        DailyNote.objects.filter(
            player__in=players_in_category(category), date=target_date, kind=DailyNote.KIND_PAUTA,
        )
        .select_related("player", "department", "created_by")
        .order_by("created_at")
    )
    by_player: dict[Any, list] = {}
    rows = []
    for n in notes:
        row = serialize_note(n, user)
        by_player.setdefault(n.player_id, []).append(row)
        rows.append(row)
    return by_player, rows


# A plan older than this is history, not the plan: the meeting reads the last
# week. With no floor the Daily was showing 40 plans of which 4 were this
# week's — the rest reached back two months and buried the current ones.
PLAN_WINDOW_DAYS = 7


def plans_by_player(category, target_date, per_player: int = 3, user=None) -> dict:
    """Standing 'plan de trabajo' entries (KIND_PLAN) per player, most recent
    first, from the last `PLAN_WINDOW_DAYS` days up to the target date (the
    meeting day included). Shown per-player in the web Daily (lesionado /
    alerta cards) and printed on each PDF slide. `user` sets `mine` so the web
    can offer delete on one's own entries. Older plans stay in the player's
    profile (Plan de trabajo card); only the meeting stops showing them."""
    desde = target_date - timedelta(days=PLAN_WINDOW_DAYS - 1)
    plans = list(
        DailyNote.objects.filter(
            player__in=players_in_category(category), kind=DailyNote.KIND_PLAN,
            date__lte=target_date, date__gte=desde,
        )
        .select_related("player", "department", "created_by")
        .order_by("-date", "-created_at")
    )
    by_player: dict[Any, list] = {}
    for n in plans:
        bucket = by_player.setdefault(n.player_id, [])
        if len(bucket) < per_player:
            bucket.append(serialize_note(n, user))
    return by_player


def serialize_note(n: DailyNote, user) -> dict:
    author = ""
    if n.created_by:
        author = (
            f"{n.created_by.first_name} {n.created_by.last_name}".strip()
            or n.created_by.username
        )
    return {
        "id": str(n.id),
        "player_id": str(n.player_id),
        "player_name": f"{n.player.first_name} {n.player.last_name}".strip(),
        "department": (
            {"id": str(n.department.id), "name": n.department.name, "slug": n.department.slug}
            if n.department else None
        ),
        "kind": n.kind,
        "date": n.date.isoformat(),
        "text": n.text,
        "author": author,
        "mine": bool(user and n.created_by_id == user.id),
        "created_at": n.created_at.isoformat(),
    }


def _to_date(raw) -> date_cls | None:
    if not raw:
        return None
    if isinstance(raw, date_cls):
        return raw
    try:
        return datetime.fromisoformat(str(raw)).date()
    except ValueError:
        return None


def _initials(p) -> str:
    return ((p.first_name or " ")[0] + (p.last_name or " ")[0]).upper()


def _coerce(raw) -> float | None:
    if raw is None or isinstance(raw, bool) or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None
