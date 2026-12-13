"""Club Deportivo O'Higgins — demo with the club's OWN data (one-time load).

    docker compose run --rm -v <dir>:/data backend \\
        python manage.py import_ohiggins_demo --dir /data          # dry run
    ... --reset --commit                                            # write

Unlike `seed_barrabases` (whose numbers are generated), every value here
comes from the files the club sent: roster, Check-IN/OUT form, GPS, VALD
exports (CMJ, IMTP, NordBord, SLJ) and the encoder. The CONFIGURATION is
cloned from U. de Chile exactly as Barrabases does it (same departments,
templates and layouts), then each cloned template is adapted to what
O'Higgins actually measures — the club's copy is its own row, so nothing here
touches U. de Chile's templates or data.

Users are NOT created here: they are created from SLAB Admin.

Rules the club asked for:
  * Only players listed in `Dim_Jugadores` are loaded; a row whose name is not
    in the roster is skipped (and counted in the report).
  * One-time load: re-running needs `--reset`, which deletes the whole club
    first (results are bulk-created, so a second pass would duplicate them).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, time, timezone as dt_timezone
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

from core.management.commands.seed_barrabases import Command as Barrabases

CLUB = "Club Deportivo O'Higgins"
SOURCE = "Universidad de Chile"
SUBDOMAIN = "ohiggins"

FILES = {
    "roster": "Dim_Jugadores.xlsx",
    "checks": "CHECK'S PLANTEL.xlsx",
    "gps": "gps.xlsx",
    "cmj": "CMJ (1).xlsx",
    "imtp": "IMTP (1).xlsx",
    "nordbord": "NORDBORD-2.xlsx",
    "slj": "SLJ.xlsx",
    "encoder": "Encoder-2.xlsx",
    "zonas": "Zonas de dolor.xlsx",
    "logo": "ohiggins.png",
}

# The club's position labels → U. de Chile's catalogue (cloned into the club).
POSICIONES = {
    "arquero": "POR", "def cen": "DC", "def lat": "L", "vol": "MC",
    "ext": "EX", "del cen": "DC2",
}


# Encoder exercises: field-key slug → label (the file's names).
EJERCICIOS = {
    "press_banca": "Press de banca",
    "remo_tumbado": "Remo tumbado",
    "sj_trap_bar": "SJ Trap Bar",
    "dl_trap_bar": "DL Trap Bar",
    "box_squat": "Box squat",
    "peso_muerto": "Peso muerto",
    "sentadilla_profunda": "Sentadilla profunda",
    "rdl": "RDL",
    "sentadilla_paralela": "Sentadilla a la paralela",
}

# Pain-zone letter (the club's table) → body-map region. "{side}" with no
# side field paints both sides — for the zones the club files as "Izq-Der".
REGIONES = {
    "A": "right_shoulder", "B": "chest", "C": "chest", "D": "left_shoulder",
    "E": "right_arm", "F": "left_arm", "G": "abdomen", "H": "abdomen", "I": "abdomen",
    "J": "right_thigh", "K": "left_thigh", "L": "right_thigh", "M": "left_thigh",
    "N": "right_thigh", "O": "left_thigh", "P": "right_knee", "Q": "left_knee",
    "R": "right_calf", "S": "left_calf", "T": "right_foot", "U": "left_foot",
    "V": "{side}_forearm", "W": "{side}_hand", "X": "head", "Y": "neck",
    "A1": "upper_back", "D1": "upper_back", "E1": "right_arm", "F1": "left_arm",
    "G1": "lower_back", "H1": "upper_back", "I1": "upper_back",
    "J1": "right_thigh", "K1": "left_thigh", "L1": "pelvis", "M1": "pelvis",
    "P1": "right_knee", "Q1": "left_knee", "R1": "right_calf", "S1": "left_calf",
    "T1": "left_calf", "U1": "right_calf", "V1": "{side}_forearm", "W1": "{side}_hand",
    "X1": "head",
}


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.lower().split())


def num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except ValueError:
        return None


def asym(v) -> float | None:
    """VALD asymmetry '9.48 R' / '3,2 L' → signed %: LEFT positive, RIGHT
    negative — the same convention as `nordico.imbalance` (L − R)."""
    if v is None:
        return None
    m = re.match(r"\s*([-\d.,]+)\s*([LR])?", str(v))
    if not m:
        return None
    x = num(m.group(1))
    if x is None:
        return None
    return round(-abs(x) if m.group(2) == "R" else abs(x), 2)


def hora(v) -> time:
    """'8:44 a,m,' / '11:57 a.m.' / '3:51 p.m.' → time. Noon when unreadable."""
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([ap])", str(v or "").lower())
    if not m:
        return time(12, 0)
    h, mi = int(m.group(1)) % 12, int(m.group(2))
    return time(h + (12 if m.group(3) == "p" else 0), mi)


def local(d: datetime, t: time | None = None) -> datetime:
    dt = datetime.combine(d.date() if isinstance(d, datetime) else d, t or time(12, 0))
    return timezone.make_aware(dt, timezone.get_current_timezone())


def utc(d: datetime, t: time) -> datetime:
    return datetime.combine(d.date(), t, tzinfo=dt_timezone.utc)


def rows(path: Path, sheet: str | None = None) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    head = [str(h).strip() if h is not None else "" for h in next(it)]
    out = []
    for r in it:
        if not any(c is not None for c in r):
            continue
        out.append({h: (r[i] if i < len(r) else None) for i, h in enumerate(head) if h})
    return out


def clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v is not None and v != ""}


# ── template adaptations ─────────────────────────────────────────────────
def N(key, label, unit="", group="Test", line=False, **kw) -> dict:
    f = {"key": key, "label": label, "type": "number", "unit": unit, "group": group}
    if line:
        f["chart_type"] = "line"
    f.update(kw)
    return f


def T(key, label, group="Test", **kw) -> dict:
    return {"key": key, "label": label, "type": "text", "group": group, **kw}


def lr(key, label, unit, group, good="up") -> list[dict]:
    """Left / right / asymmetry triplet for unilateral VALD tests."""
    return [
        N(f"{key}_izq", f"{label} — izquierda", unit, group, line=True, direction_of_good=good),
        N(f"{key}_der", f"{label} — derecha", unit, group, line=True, direction_of_good=good),
        N(f"{key}_asym", f"{label} — asimetría (+izq / −der)", "%", group, line=True,
          direction_of_good="neutral"),
    ]


GPS_EXTRA = [
    N("dist_baja", "Distancia a baja intensidad", "m", "Distancia"),
    N("dist_alta", "Distancia a alta intensidad", "m", "Distancia"),
    N("band_hsr", "Banda HSR", "m", "Distancia"),
    N("acc_25", "Acc > 2,5", "n", "Aceleración"),
    N("dec_25", "Dec > 2,5", "n", "Aceleración"),
    N("acc_dec_25", "Acc + Dec > 2,5", "n", "Aceleración", line=True),
    N("max_acc", "Aceleración máxima", "m/s²", "Aceleración"),
    N("pct_vmax", "Velocidad máx. (% de su máxima)", "%", "Velocidad"),
    T("fase", "Fase", "Sesión"),
    N("microciclo", "Microciclo", "", "Sesión"),
    T("md_label", "Día de microciclo (MD)", "Sesión"),
    T("turno", "Turno", "Sesión"),
]
GPS_RELABEL = {
    # U. de Chile's labels carry ITS thresholds; O'Higgins' export does not
    # say which ones it uses, so the copy must not claim them.
    "hsr": "HSR", "sprint_dist": "Distancia sprint", "acc": "Acc > 3,5",
    "dec": "Dec > 3,5", "acc_dec": "Acc + Dec > 3,5",
}

ADAPT = {
    "checkin_fisico": {
        "name": "Check-IN",
        "keep": ["recuperacion", "cuerpo", "sueno", "total_bienestar", "molestia"],
        "add": [{"key": "zona_principal", "label": "Zona de dolor (principal)", "type": "categorical",
                 "group": "Bienestar", "options": [], "option_labels": {}, "option_regions": {}},
                T("comentario", "¿Algo que comentar?", "Bienestar", multiline=True, rows=2),
                T("carga_extra", "¿Tuve alguna carga extra el día de ayer?", "Bienestar")],
        "patch": {"total_bienestar": {"formula": "[recuperacion] + [cuerpo]"}},
        "wellness": {"role": "checkin",
                     "items": [["recuperacion", "Recuperación"], ["cuerpo", "Cuerpo"]],
                     "dimensions": [["recuperacion", "Recuperación"], ["cuerpo", "Cuerpo"]]},
    },
    "checkout_formativo": {
        "name": "Check-OUT",
        "keep": ["duracion_min", "rpe", "carga_interna"],
        "wellness": {"role": "checkout", "items": [], "dimensions": [["rpe", "RPE"]]},
    },
    "gps_sesion": {"add": GPS_EXTRA, "relabel": GPS_RELABEL},
    "gps_partido": {"add": GPS_EXTRA, "relabel": GPS_RELABEL},
    "cmj": {
        "add": [N("peso_corporal", "Peso corporal", "kg"),
                N("contraction_time", "Contraction Time", "ms", line=True, direction_of_good="down"),
                N("peak_landing_force", "Peak Landing Force", "N", line=True),
                N("conc_peak_force_bm", "Concentric Peak Force / BM", "N/kg", line=True,
                  direction_of_good="up"),
                N("conc_rfd_bm", "Concentric RFD / BM", "N/s/kg", line=True, direction_of_good="up"),
                N("ecc_duration", "Eccentric Duration", "ms", line=True),
                N("asym_conc_impulse", "Asimetría impulso concéntrico (+izq / −der)", "%", line=True,
                  direction_of_good="neutral"),
                N("asym_ecc_decel", "Asimetría impulso desaceleración excéntrica (+izq / −der)", "%",
                  line=True, direction_of_good="neutral"),
                N("asym_landing", "Asimetría peak landing force (+izq / −der)", "%", line=True,
                  direction_of_good="neutral")],
    },
    "imtp": {
        "add": [N("peso_corporal", "Peso corporal", "kg"),
                N("rfd_100ms", "RFD-100ms", "N/s", line=True, direction_of_good="up"),
                N("force_100ms", "Force at 100ms", "N", line=True, direction_of_good="up"),
                N("time_80pct", "Tiempo al 80% del peak", "s", line=True, direction_of_good="down")],
    },
    "nordico": {
        "add": [N("left_torque", "L Max Torque", "Nm", line=True, direction_of_good="up"),
                N("right_torque", "R Max Torque", "Nm", line=True, direction_of_good="up"),
                N("left_avg", "L Avg Force", "N"), N("right_avg", "R Avg Force", "N"),
                N("left_per_kg", "L Max Force / kg", "N/kg", line=True, direction_of_good="up"),
                N("right_per_kg", "R Max Force / kg", "N/kg", line=True, direction_of_good="up")],
    },
    "iso_prono": {
        "add": [N("torque_izq", "Torque máx. — izquierda", "Nm", line=True, direction_of_good="up"),
                N("torque_der", "Torque máx. — derecha", "Nm", line=True, direction_of_good="up")],
    },
}

NEW_TEMPLATES = {
    "slj": ("medico", "Single Leg Jump (SLJ)", {
        "fields": [N("peso_corporal", "Peso corporal", "kg"),
                   *lr("altura", "Altura de salto", "cm", "Altura"),
                   *lr("landing", "Peak landing force", "N", "Aterrizaje", good="neutral"),
                   *lr("potencia", "Peak power / BM", "W/kg", "Potencia"),
                   *lr("rsi", "RSI-modified", "m/s", "RSI")]}),
    # One result per player · DAY, with fields per exercise. No widget can
    # filter rows by a categorical value, so "1RM de press de banca" has to be
    # its own field to be chartable (same shape as U. de Chile's `fuerza`).
    "encoder": ("fisico", "Encoder (fuerza-velocidad)", {
        "fields": [f for clave, nombre in EJERCICIOS.items() for f in (
            N(f"rm_{clave}", f"{nombre} — 1RM estimado", "kg", nombre, line=True,
              direction_of_good="up"),
            N(f"carga_{clave}", f"{nombre} — carga máxima", "kg", nombre, line=True,
              direction_of_good="up"),
            N(f"vmp_{clave}", f"{nombre} — VMP con la carga máxima", "m/s", nombre, line=True,
              direction_of_good="up"),
            N(f"pot_{clave}", f"{nombre} — potencia máxima", "W", nombre, direction_of_good="up"),
        )]}),
}


# ── layouts ──────────────────────────────────────────────────────────────
DEPARTAMENTOS = ("fisico", "medico")


def W(chart, title, src, span=12, **cfg) -> dict:
    """A widget. `src`: [(template slug, field keys, aggregation, param)]."""
    return {"chart": chart, "title": title, "src": src, "span": span, "cfg": cfg}


GPS_PARTIDO = ["tot_dist", "hsr", "sprint_dist", "player_load", "max_vel", "acc_dec",
               "acc_dec_25", "mpm"]
GPS_SESION = ["tot_dur", "tot_dist", "hsr", "sprint_dist", "player_load", "acc_dec", "max_vel"]
AMBOS = lambda campos: [("gps_sesion", campos, "all", 3), ("gps_partido", campos, "all", 3)]  # noqa: E731
RM = [f"rm_{k}" for k in EJERCICIOS]
VMP = [f"vmp_{k}" for k in EJERCICIOS]

PLAYER_LAYOUTS = {
    "fisico": [
        ("GPS — partidos", [
            W("line_with_selector", "Métricas por partido — evolución",
              [("gps_partido", GPS_PARTIDO, "all", 3)]),
            W("grouped_bar", "Distancia + HSR — últimos 5 partidos",
              [("gps_partido", ["tot_dist", "hsr"], "last_n", 5)], 6),
            W("comparison_table", "Últimos 3 partidos",
              [("gps_partido", ["tot_dur", "tot_dist", "hsr", "sprint_dist", "player_load",
                                "max_vel"], "last_n", 3)], 6),
        ]),
        ("GPS — entrenamientos", [
            W("kpi_card", "Distancia total", AMBOS(["tot_dist"]), 4,
              field="tot_dist", agg="mean", md_filter=True),
            W("kpi_card", "Player Load", AMBOS(["player_load"]), 4,
              field="player_load", agg="mean", md_filter=True),
            W("kpi_card", "HSR", AMBOS(["hsr"]), 4, field="hsr", agg="mean", md_filter=True),
            W("dual_axis_bar_line", "Distancia total y Player Load",
              AMBOS(["tot_dist", "player_load"]), bars="tot_dist", line="player_load",
              md_filter=True),
            W("training_radar", "Entrenamiento vs carga de partido (%)",
              [("gps_sesion", ["tot_dist", "hsr", "sprint_dist", "player_load", "mpm",
                               "max_vel", "acc", "dec"], "latest", 3)], 6),
            W("line_with_selector", "Entrenamientos — evolución",
              [("gps_sesion", ["tot_dist", "player_load", "hsr", "acc_dec_25", "max_vel"],
                "all", 3)], 6),
            W("session_log", "Registro de sesiones", AMBOS(GPS_SESION), md_filter=True),
        ]),
        ("Carga interna (Check-OUT)", [
            W("line_with_selector", "Carga interna, RPE y duración",
              [("checkout_formativo", ["carga_interna", "rpe", "duracion_min"], "all", 3)]),
        ]),
        ("Fuerza — encoder", [
            W("line_with_selector", "1RM estimado por ejercicio", [("encoder", RM, "all", 3)], 6),
            W("line_with_selector", "Velocidad (VMP) con la carga máxima",
              [("encoder", VMP, "all", 3)], 6),
        ]),
    ],
    "medico": [
        ("Check-IN", [
            W("line_with_selector", "Recuperación (1–10) y cuerpo (1–5)",
              [("checkin_fisico", ["recuperacion", "cuerpo"], "all", 3)], 6),
            W("body_map_heatmap", "Zonas de dolor reportadas",
              [("checkin_fisico", ["zona_principal"], "all", 3)], 6),
        ]),
        ("Salto", [
            W("line_with_selector", "CMJ — evolución",
              [("cmj", ["jump_height", "rsi_modified", "peak_power_bodymass", "contraction_time",
                        "conc_peak_force_bm", "conc_rfd_bm"], "all", 3)]),
            W("comparison_table", "CMJ — asimetrías (+izq / −der)",
              [("cmj", ["asym_conc_impulse", "asym_ecc_decel", "asym_landing"], "last_n", 5)], 6),
            W("comparison_table", "Single Leg Jump",
              [("slj", ["altura_izq", "altura_der", "altura_asym", "rsi_izq", "rsi_der",
                        "rsi_asym"], "last_n", 3)], 6),
        ]),
        ("Isquiotibiales (NordBord)", [
            W("line_with_selector", "Nórdico — fuerza izq/der e imbalance",
              [("nordico", ["left_max", "right_max", "imbalance", "left_per_kg", "right_per_kg"],
                "all", 3)], 6),
            W("line_with_selector", "ISO Prone — fuerza izq/der y asimetría",
              [("iso_prono", ["fuerza_izq", "fuerza_der", "asimetria"], "all", 3)], 6),
        ]),
        ("IMTP", [
            W("line_with_selector", "IMTP — evolución",
              [("imtp", ["peak_vertical_force", "peak_force_bodymass", "rfd_100ms", "force_100ms"],
                "all", 3)]),
        ]),
    ],
}

# (department, name, slug, default period in days, sections). 90 days: the
# files end in November, and a 30-day window would open on an empty board.
TEAM_LAYOUTS = [
    ("fisico", "General", "general", 90, [
        ("Resumen del período", [
            W("team_kpi_card", "Distancia total", AMBOS(["tot_dist"]), 4,
              field="tot_dist", agg="mean", team=True, md_filter=True),
            W("team_kpi_card", "Player Load", AMBOS(["player_load"]), 4,
              field="player_load", agg="mean", team=True, md_filter=True),
            W("team_kpi_card", "HSR", AMBOS(["hsr"]), 4,
              field="hsr", agg="mean", team=True, md_filter=True),
            W("team_dual_axis_bar_line", "Distancia total y Player Load por sesión",
              AMBOS(["tot_dist", "player_load"]), bars="tot_dist", line="player_load",
              team=True, md_filter=True),
        ]),
        ("Por jugador", [
            W("team_roster_matrix", "Jugador × métrica (última sesión)",
              [("gps_sesion", GPS_SESION, "latest", 3)], coloring="vs_team_range"),
            W("team_leaderboard", "Distancia total acumulada", [("gps_sesion", ["tot_dist"], "all", 3)],
              6, limit=20, order="desc", style="vertical_bars", aggregator="sum"),
            W("team_leaderboard", "Player Load acumulado", [("gps_sesion", ["player_load"], "all", 3)],
              6, limit=20, order="desc", style="vertical_bars", aggregator="sum"),
            W("team_session_log", "Sesión por jugador", AMBOS(GPS_SESION),
              team=True, limit=500, md_filter=True),
        ]),
        ("Carga interna (Check-OUT)", [
            W("team_trend_line", "Carga interna promedio (RPE × min)",
              [("checkout_formativo", ["carga_interna"], "all", 3)], bucket_size="day"),
        ]),
        ("Fuerza — encoder", [
            W("team_leaderboard", "1RM estimado — Press de banca",
              [("encoder", ["rm_press_banca"], "all", 3)], 6,
              limit=20, order="desc", style="vertical_bars", aggregator="max"),
            W("team_leaderboard", "1RM estimado — SJ Trap Bar",
              [("encoder", ["rm_sj_trap_bar"], "all", 3)], 6,
              limit=20, order="desc", style="vertical_bars", aggregator="max"),
        ]),
    ]),
    ("medico", "General", "general", 90, [
        ("Check-IN del plantel", [
            W("team_daily_grouped_bars", "Recuperación promedio (1–10)",
              [("checkin_fisico", ["recuperacion"], "all", 3)], 6,
              y_min=1, y_max=10, decimals=1, day_limit=7, show_total_line=False,
              field_colors={"recuperacion": "#16a34a"}),
            W("team_daily_grouped_bars", "Cuerpo promedio (1–5)",
              [("checkin_fisico", ["cuerpo"], "all", 3)], 6,
              y_min=1, y_max=5, decimals=1, day_limit=7, show_total_line=False,
              field_colors={"cuerpo": "#0ea5e9"}),
        ]),
        ("Salto", [
            W("team_roster_matrix", "CMJ — último test",
              [("cmj", ["jump_height", "rsi_modified", "peak_power_bodymass", "contraction_time"],
                "latest", 3)], coloring="vs_team_range"),
            W("team_boxplot", "CMJ — altura de salto: historia y último test",
              [("cmj", ["jump_height"], "all", 3)], sort="name"),
            W("team_roster_matrix", "Single Leg Jump — izquierda / derecha",
              [("slj", ["altura_izq", "altura_der", "altura_asym", "rsi_asym"], "latest", 3)]),
        ]),
        ("Isquiotibiales y fuerza isométrica", [
            W("team_horizontal_comparison", "Nórdico — fuerza izq/der e imbalance",
              [("nordico", ["left_max", "right_max", "imbalance"], "latest", 3)], mode="multi_field"),
            W("team_horizontal_comparison", "ISO Prone — fuerza izq/der y asimetría",
              [("iso_prono", ["fuerza_izq", "fuerza_der", "asimetria"], "latest", 3)],
              mode="multi_field"),
            W("team_horizontal_comparison", "IMTP — Peak Vertical Force",
              [("imtp", ["peak_vertical_force"], "latest", 3)], mode="multi_field"),
        ]),
    ]),
]

MATCH_REPORT = [
    ("General", [
        W("team_match_summary", "Totales del partido",
          [("gps_partido", ["tot_dist", "mpm", "hsr", "sprint_dist", "player_load", "acc_dec",
                            "max_vel"], "latest", 3)], per_player_aggregator="latest"),
        W("team_horizontal_comparison", "Distancia + metros por minuto",
          [("gps_partido", ["tot_dist", "mpm"], "latest", 3)], mode="multi_field"),
        W("team_stacked_bars", "Aceleraciones y desaceleraciones (> 3,5)",
          [("gps_partido", ["acc", "dec", "acc_dec"], "latest", 3)],
          order="desc", aggregator="sum",
          field_colors={"acc_total": "#dc2626", "dec_total": "#0ea5e9", "acc_dec_total": "#facc15"}),
        W("team_roster_matrix", "Resumen jugador × métrica",
          [("gps_partido", ["tot_dur", "tot_dist", "mpm", "hsr", "sprint_dist", "player_load",
                            "acc_dec", "max_vel"], "latest", 3)], coloring="vs_team_range"),
    ]),
    ("Detalle por jugador", [
        W("team_leaderboard", "Distancia sprint", [("gps_partido", ["sprint_dist"], "latest", 3)], 6,
          limit=20, order="desc", style="vertical_bars", aggregator="sum"),
        W("team_leaderboard", "Velocidad máxima", [("gps_partido", ["max_vel"], "latest", 3)], 6,
          limit=20, order="desc", style="vertical_bars", aggregator="max"),
        W("team_leaderboard", "Player Load", [("gps_partido", ["player_load"], "latest", 3)], 6,
          limit=20, order="desc", style="vertical_bars", aggregator="sum"),
    ]),
]


class Command(Barrabases):
    help = "Club demo O'Higgins con los datos que envió el club (carga única)."

    def add_arguments(self, parser):
        parser.add_argument("--dir", required=True, help="Carpeta con los archivos del club.")
        parser.add_argument("--club", default=CLUB)
        parser.add_argument("--source", default=SOURCE)
        parser.add_argument("--no-photos", action="store_true")
        parser.add_argument("--commit", action="store_true")
        parser.add_argument("--reset", action="store_true",
                            help="Borra el club antes de cargarlo (re-corridas).")

    def handle(self, *args, **opts):
        from core.models import Club
        from exams.models import ExamResult

        base = Path(opts["dir"])
        faltan = [f for f in FILES.values() if not (base / f).exists()]
        if faltan:
            raise CommandError(f"Faltan archivos en {base}: {faltan}")
        origen = Club.objects.filter(name=opts["source"]).first()
        if origen is None:
            raise CommandError(f"No existe el club de origen '{opts['source']}'.")

        self.base = base
        self.rep: dict[str, object] = {}
        self.avisos: list[str] = []
        self.fuera = Counter()        # names not in the roster, by file

        with transaction.atomic():
            if opts["reset"]:
                self._reset(opts["club"])
            elif ExamResult.objects.filter(player__category__club__name=opts["club"]).exists():
                raise CommandError("El club ya tiene datos: usa --reset para recargarlo.")
            club = self._club(opts["club"])
            self._identidad(club)
            deptos = self._departamentos(club, origen)
            self._posiciones(club, origen)
            pe = self._primer_equipo(club, deptos)
            plantillas = self._plantillas(club, origen, deptos)
            por_slug = {t.slug: t for t in plantillas.values()}
            self._adaptar(por_slug)
            for slug, (dslug, nombre, schema) in NEW_TEMPLATES.items():
                por_slug[slug] = self._nueva(deptos[dslug], slug, nombre, schema)
            self.plantel = self._plantel(pe, club, fotos=not opts["no_photos"])

            con_datos: dict = defaultdict(set)
            for slug, n in self._cargar(pe, deptos, por_slug).items():
                self.rep[f"resultados · {slug}"] = n
                if n:
                    con_datos[por_slug[slug].id].add(pe.id)
            self._aplicabilidad({**plantillas, **{s: por_slug[s] for s in NEW_TEMPLATES}},
                                con_datos)
            self._layouts_ohiggins(club, origen, pe, deptos, por_slug)
            self._refrescar_estado(pe)
            if not opts["commit"]:
                transaction.set_rollback(True)

        for archivo, n in sorted(self.fuera.items()):
            self.avisos.append(f"{archivo}: {n} filas de jugadores fuera de Dim_Jugadores (omitidas)")
        self._imprimir(opts)

    # ── club ─────────────────────────────────────────────────────────────
    def _identidad(self, club) -> None:
        from core import tenancy

        if not club.subdomain:
            club.subdomain = tenancy.validate_for(club, SUBDOMAIN)
        if not club.logo:
            data = (self.base / FILES["logo"]).read_bytes()
            club.logo.save("ohiggins.png", ContentFile(data), save=False)
        club.save()
        self.rep["subdominio"] = club.subdomain

    def _primer_equipo(self, club, deptos):
        from core.models import Category

        pe, _ = Category.objects.get_or_create(
            club=club, name="Primer Equipo", defaults={"is_senior": True})
        # Only the departments the club sent data for: an empty tab in a demo
        # reads as something broken.
        pe.departments.set([deptos[s] for s in DEPARTAMENTOS])
        return pe

    def _departamentos(self, club, origen) -> dict:
        """Only the departments the club sent data for. The rest would show as
        empty tabs and empty forms in the demo."""
        from core.models import Department

        out = {}
        for d in Department.objects.filter(club=origen, slug__in=DEPARTAMENTOS):
            out[d.slug], _ = Department.objects.get_or_create(
                club=club, slug=d.slug, defaults={"name": d.name})
        self.rep["departamentos"] = len(out)
        return out

    # ── templates ────────────────────────────────────────────────────────
    def _plantillas(self, club, origen, deptos) -> dict:
        """Clone only the source templates this club has data for (ADAPT); the
        rest of U. de Chile's exams (lesiones, ck, notas diarias, …) would sit
        empty in every form and in "Subir datos"."""
        from exams.models import ExamTemplate

        out = super()._plantillas(club, origen, deptos)
        sobran = [t.id for t in out.values() if t.slug not in ADAPT]
        ExamTemplate.objects.filter(id__in=sobran).delete()
        out = {k: t for k, t in out.items() if t.slug in ADAPT}
        self.rep["plantillas"] = len(out)
        return out

    def _adaptar(self, por_slug) -> None:
        zonas = {str(r["Letra"]).strip().upper(): str(r["Zona"]).strip()
                 for r in rows(self.base / FILES["zonas"])
                 if r.get("Letra") and norm(r.get("Zona")) != "nada"}
        for slug, cfg in ADAPT.items():
            tpl = por_slug.get(slug)
            if tpl is None:
                self.avisos.append(f"El origen no tiene la plantilla '{slug}'.")
                continue
            schema = dict(tpl.config_schema or {})
            campos = list(schema.get("fields") or [])
            if "keep" in cfg:
                campos = [f for f in campos if f["key"] in cfg["keep"]]
            claves = {f["key"] for f in campos}
            campos += [dict(f) for f in cfg.get("add", []) if f["key"] not in claves]
            for f in campos:
                f.update(cfg.get("patch", {}).get(f["key"], {}))
                if f["key"] in cfg.get("relabel", {}):
                    f["label"] = cfg["relabel"][f["key"]]
                if slug == "checkin_fisico" and f["key"] == "molestia":
                    f["option_labels"] = zonas
                if slug == "checkin_fisico" and f["key"] == "zona_principal":
                    f["options"] = list(zonas)
                    f["option_labels"] = zonas
                    f["option_regions"] = {k: REGIONES[k] for k in zonas if k in REGIONES}
            schema["fields"] = campos
            if "wellness" in cfg:
                schema["wellness"] = cfg["wellness"]
            tpl.config_schema = schema
            if "name" in cfg:
                tpl.name = cfg["name"]
            tpl.save()
            tpl.rebuild_template_fields()

    def _nueva(self, depto, slug, nombre, schema):
        from exams.models import ExamTemplate

        tpl = ExamTemplate.objects.filter(department=depto, slug=slug).first()
        if tpl is None:
            tpl = ExamTemplate.objects.create(
                department=depto, slug=slug, name=nombre, config_schema=schema,
                input_config={"input_modes": ["single", "team_table"],
                              "default_input_mode": "single", "allow_event_link": False},
                version=1, is_active_version=True)
            tpl.family_id = tpl.id
            tpl.save(update_fields=["family_id"])
            tpl.rebuild_template_fields()
        return tpl

    # ── roster ───────────────────────────────────────────────────────────
    def _plantel(self, pe, club, *, fotos: bool) -> dict:
        from core.models import Player, Position

        pos = {p.abbreviation: p for p in Position.objects.filter(club=club)}
        plantel, nuevas_fotos = {}, 0
        for r in rows(self.base / FILES["roster"]):
            nombre = " ".join(str(r.get("Name") or "").split())
            if not nombre:
                continue
            partes = nombre.split(" ")
            first, last, second = partes[0], " ".join(partes[1:2]), " ".join(partes[2:])
            p, _ = Player.objects.get_or_create(
                category=pe, first_name=first, last_name=last, second_last_name=second,
                defaults={"is_active": True, "sex": "M", "nationality": ""})
            p.position = pos.get(POSICIONES.get(norm(r.get("Posición")), ""))
            p.secondary_position = pos.get(POSICIONES.get(norm(r.get("Posición 2")), ""))
            url = str(r.get("Fotos") or "").strip()
            if url:
                p.photo_url = url
                if fotos and not p.photo:
                    nuevas_fotos += self._foto(p, url)
            p.save()
            plantel[norm(nombre)] = p
        self.rep["jugadores"] = len(plantel)
        self.rep["fotos"] = nuevas_fotos
        return plantel

    def _foto(self, p, url) -> int:
        """A stored copy, as the formativo sync does: an external link breaks."""
        import urllib.request

        try:
            with urllib.request.urlopen(url, timeout=15) as resp:  # noqa: S310 — fixed CDN URLs
                data = resp.read()
        except Exception:  # noqa: BLE001 — a photo is a nicety; photo_url stays as fallback
            self.avisos.append(f"Sin foto para {p}: no se pudo descargar.")
            return 0
        ext = url.rsplit(".", 1)[-1].lower()[:4] if "." in url.rsplit("/", 1)[-1] else "png"
        p.photo.save(f"ohiggins-{p.id}.{ext}", ContentFile(data), save=False)
        return 1

    def _jugador(self, nombre, archivo):
        p = self.plantel.get(norm(nombre))
        if p is None and nombre:
            self.fuera[archivo] += 1
        return p

    # ── data ─────────────────────────────────────────────────────────────
    def _cargar(self, pe, deptos, por_slug) -> dict[str, int]:
        from exams.calculations import compute_result_data
        from exams.models import ExamResult
        from exams.gps_session_ingest import get_or_create_match_event
        from events.models import EventParticipant

        pend: dict[str, list] = defaultdict(list)   # slug → [(player, when, raw, event)]

        # Check-IN: the latest answer of the day counts (a resubmission).
        ultimos = {}
        for r in rows(self.base / FILES["checks"], "CHECK IN"):
            ts = r.get("Marca temporal")
            p = self._jugador(r.get("NOMBRE Y APELLIDO"), "CHECK IN")
            if p is None or not isinstance(ts, datetime):
                continue
            zonas = [z.strip().upper() for z in re.split(r"[,;/]", str(r.get("ZONA DOLOR") or ""))
                     if z.strip() and norm(z) != "nada"]
            coment = str(r.get("Algo que comentar?") or "").strip()
            raw = clean({
                "recuperacion": num(r.get("RECUPERACIÓN")),
                "cuerpo": num(r.get("¿CÓMO SIENTES TU CUERPO HOY?")),
                "sueno": num(r.get("¿CÓMO DORMISTE HOY?")),
                "molestia": ", ".join(zonas),
                "zona_principal": zonas[0] if zonas else "",
                "comentario": "" if norm(coment) in {"", "nada", "no"} else coment,
                "carga_extra": str(r.get("Tuve alguna carga extra el día de ayer?") or "").strip(),
            })
            clave = (p.id, ts.date())
            if clave not in ultimos or ultimos[clave][1] < ts:
                ultimos[clave] = (p, ts, raw)
        for p, ts, raw in ultimos.values():
            pend["checkin_fisico"].append((p, local(ts, ts.time()), raw, None))

        for r in rows(self.base / FILES["checks"], "CHECK OUT"):
            ts = r.get("Marca temporal")
            p = self._jugador(r.get("NOMBRE Y APELLIDO"), "CHECK OUT")
            if p is None or not isinstance(ts, datetime) or num(r.get("PERCEPCIÓN DEL ESFUERZO")) is None:
                continue
            pend["checkout_formativo"].append((p, local(ts, ts.time()), clean({
                "rpe": num(r.get("PERCEPCIÓN DEL ESFUERZO")),
                "duracion_min": num(r.get("DURACIÓN")),
            }), None))

        # GPS: a row without duration is an empty export line.
        eventos = {}
        for r in rows(self.base / FILES["gps"]):
            p = self._jugador(r.get("Name"), "gps")
            dur, d = num(r.get("Total Duration")), r.get("Date")
            if p is None or not dur or not isinstance(d, datetime):
                continue
            tipo = str(r.get("Tipo") or "Entrenamiento").strip()
            md = r.get("MD")
            md = str(md).strip() if md not in (None, 0, 0.0, "0") else ""
            turno = str(r.get("Turno") or "").strip()
            fase = str(r.get("Fase") or "").strip()
            dist = num(r.get("Total Distance (m)"))
            raw = clean({
                "fecha": d.date().isoformat(),
                "tot_dur": dur, "tot_dist": dist,
                "mpm": round(dist / dur, 1) if dist else None,
                "player_load": num(r.get("Total Player Load")),
                "hsr": num(r.get("HSR")), "sprint_dist": num(r.get("Sprint (m)")),
                "sprints": num(r.get("Nº Sprints")),
                "max_vel": num(r.get("Maximum Velocity (km/h)")),
                "acc": num(r.get("Nº Ace  3,5")), "dec": num(r.get("Nº Des  3,5")),
                "acc_dec": num(r.get("Acc+Des 3,5")),
                "acc_25": num(r.get("Nº Ace 2,5")), "dec_25": num(r.get("Nº Des 2,5")),
                "acc_dec_25": num(r.get("Acc+Des 2,5")),
                "dist_baja": num(r.get("LowR")), "dist_alta": num(r.get("Hight R")),
                "band_hsr": num(r.get("BandHSR")),
                "max_acc": num(r.get("Max Acceleration")) or None,
                "pct_vmax": num(r.get("Máx Vel (%Máx)")) or None,
                "fase": fase, "microciclo": num(r.get("Microciclo")) or None,
                "md_label": md, "turno": turno,
            })
            if md:
                raw["md_label_source"] = "club"   # exams.microcycle: never relabelled
            cuando = local(d, time(16, 0) if turno == "PM" else time(10, 0))
            if tipo.startswith("Partido"):
                raw["sesion"] = tipo
                ev = None
                if tipo == "Partido":   # the first team's match; S20/SA are other squads
                    if d.date() not in eventos:
                        eventos[d.date()], _ = get_or_create_match_event(
                            pe, deptos["fisico"], d.date(), ["Partido"])
                    ev = eventos[d.date()]
                    cuando = ev.starts_at
                pend["gps_partido"].append((p, cuando, raw, ev))
            else:
                raw["sesion"] = " · ".join(x for x in (md or fase, turno) if x)
                raw["tipo_sesion"] = "entrenamiento"
                pend["gps_sesion"].append((p, cuando, raw, None))
        self.rep["partidos (eventos)"] = len(eventos)

        # VALD ForceDecks.
        for r in rows(self.base / FILES["cmj"]):
            p = self._jugador(r.get("Name"), "CMJ")
            if p is None or not isinstance(r.get("Date"), datetime):
                continue
            if (num(r.get("Additional Load [kg]")) or 0) > 0:
                self.rep["cmj con carga (omitidos)"] = self.rep.get("cmj con carga (omitidos)", 0) + 1
                continue
            pend["cmj"].append((p, local(r["Date"], hora(r.get("Time"))), clean({
                "jump_height": num(r.get("Jump Height (Imp-Mom) [cm]")),
                "peak_power_bodymass": num(r.get("Peak Power / BM [W/kg]")),
                "rsi_modified": num(r.get("RSI-modified [m/s]")),
                "peso_corporal": num(r.get("BW [KG]")),
                "contraction_time": num(r.get("Contraction Time [ms]")),
                "peak_landing_force": num(r.get("Peak Landing Force [N]")),
                "conc_peak_force_bm": num(r.get("Concentric Peak Force / BM [N/kg]")),
                "conc_rfd_bm": num(r.get("Concentric RFD / BM [N/s/kg]")),
                "ecc_duration": num(r.get("Eccentric Duration [ms]")),
                "asym_conc_impulse": asym(r.get("Concentric Impulse % (Asym) (%)")),
                "asym_ecc_decel": asym(r.get("Eccentric Deceleration Impulse % (Asym) (%)")),
                "asym_landing": asym(r.get("Peak Landing Force % (Asym) (%)")),
            }), None))

        for r in rows(self.base / FILES["imtp"]):
            p = self._jugador(r.get("Name"), "IMTP")
            if p is None or not isinstance(r.get("Date"), datetime):
                continue
            pend["imtp"].append((p, local(r["Date"], hora(r.get("Time"))), clean({
                "peak_vertical_force": num(r.get("Peak Vertical Force [N]")),
                "peak_force_bodymass": num(r.get("Peak Vertical Force / BM [N/kg]")),
                "rfd_100ms": num(r.get("RFD - 100ms [N/s]")),
                "force_100ms": num(r.get("Force at 100ms [N]")),
                "time_80pct": num(r.get("Start Time to 80% Net Peak Force [s]")),
                "peso_corporal": num(r.get("BW [KG]")),
            }), None))

        for r in rows(self.base / FILES["slj"]):
            p = self._jugador(r.get("Name"), "SLJ")
            if p is None or not isinstance(r.get("Date"), datetime):
                continue
            raw = {"peso_corporal": num(r.get("BW [KG]"))}
            for key, col in (("altura", "Jump Height (Imp-Mom) [cm]"),
                             ("landing", "Peak Landing Force [N]"),
                             ("potencia", "Peak Power / BM [W/kg]"),
                             ("rsi", "RSI-modified [m/s]")):
                raw[f"{key}_izq"] = num(r.get(f"{col} (L)"))
                raw[f"{key}_der"] = num(r.get(f"{col} (R)"))
                raw[f"{key}_asym"] = asym(r.get(f"{col} (Asym)(%)"))
            pend["slj"].append((p, local(r["Date"], hora(r.get("Time"))), clean(raw), None))

        # NordBord: Nordic → nordico, ISO Prone → iso_prono. Times are UTC.
        for r in rows(self.base / FILES["nordbord"]):
            p = self._jugador(r.get("Name"), "NORDBORD")
            if p is None or not isinstance(r.get("Date UTC"), datetime):
                continue
            cuando = utc(r["Date UTC"], hora(r.get("Time UTC")))
            test = norm(r.get("Test"))
            if test == "nordic":
                pend["nordico"].append((p, cuando, clean({
                    "left_max": num(r.get("L Max Force (N)")),
                    "right_max": num(r.get("R Max Force (N)")),
                    "left_torque": num(r.get("L Max Torque (Nm)")),
                    "right_torque": num(r.get("R Max Torque (Nm)")),
                    "left_avg": num(r.get("L Avg Force (N)")),
                    "right_avg": num(r.get("R Avg Force (N)")),
                    "left_per_kg": num(r.get("L Max Force Per Kg (N/kg)")),
                    "right_per_kg": num(r.get("R Max Force Per Kg (N/kg)")),
                }), None))
            elif test == "iso prone":
                imb = num(r.get("Max Imbalance (%)"))
                pend["iso_prono"].append((p, cuando, clean({
                    "fuerza_izq": num(r.get("L Max Force (N)")),
                    "fuerza_der": num(r.get("R Max Force (N)")),
                    "asimetria": round(abs(imb), 2) if imb is not None else None,
                    "torque_izq": num(r.get("L Max Torque (Nm)")),
                    "torque_der": num(r.get("R Max Torque (Nm)")),
                }), None))

        # Encoder: one result per player · day; per exercise, the heaviest
        # load of the day and the best rep at that load (its 1RM estimate and
        # VMP) — the reps summarised, since a chart reads one number per day.
        por_ej = {norm(v): k for k, v in EJERCICIOS.items()}
        reps = defaultdict(lambda: defaultdict(list))
        for r in rows(self.base / FILES["encoder"]):
            p = self._jugador(r.get("Nombre"), "Encoder")
            clave = por_ej.get(norm(r.get("Ejercicio")))
            if p is None or not isinstance(r.get("Fecha"), datetime) or clave is None:
                continue
            reps[(p, r["Fecha"].date())][clave].append(r)
        for (p, d), por_clave in reps.items():
            raw = {}
            for clave, rs in por_clave.items():
                cargas = [c for c in (num(x.get("Carga")) for x in rs) if c is not None]
                if not cargas:
                    continue
                tope = max(cargas)
                mejor = max((x for x in rs if num(x.get("Carga")) == tope),
                            key=lambda x: num(x.get("Vmp")) or 0)
                raw[f"carga_{clave}"] = tope
                raw[f"rm_{clave}"] = num(mejor.get("1RM"))
                raw[f"vmp_{clave}"] = num(mejor.get("Vmp"))
                raw[f"pot_{clave}"] = max((v for v in (num(x.get("Potencia")) for x in rs)
                                           if v is not None), default=None)
            if raw:
                pend["encoder"].append((p, local(datetime.combine(d, time(12, 0))), clean(raw), None))

        # Write.
        out = {}
        for slug, items in pend.items():
            tpl = por_slug[slug]
            objs = []
            for p, cuando, raw, ev in items:
                datos, snap = compute_result_data(tpl, raw, player=p)
                objs.append(ExamResult(player=p, template=tpl, recorded_at=cuando,
                                       result_data=datos, inputs_snapshot=snap, event=ev))
            ExamResult.objects.bulk_create(objs, batch_size=500)
            out[slug] = len(objs)
            for p, _, _, ev in items:
                if ev is not None:
                    EventParticipant.objects.get_or_create(
                        event=ev, player=p,
                        defaults={"attendance": EventParticipant.Attendance.ATTENDED})
        return out

    # ── layouts: designed for O'Higgins' data, not copied ────────────────
    def _layouts_ohiggins(self, club, origen, pe, deptos, por_slug) -> None:
        """Player and team dashboards built from PLAYER_LAYOUTS / TEAM_LAYOUTS.

        Not cloned from U. de Chile on purpose: its layouts chart fields this
        club does not measure (HMLD, HIAA, energía, ánimo, CK…), use its
        scales (a 1–5 Check-IN) and its thresholds in labels ("> 25 km/h"),
        and miss what O'Higgins does have (Player Load, encoder, SLJ, ISO
        Prone, pain zones). Only the match report's structure is reused.
        """
        from dashboards.models import (
            DepartmentLayout, LayoutSection, TeamReportLayout, TeamReportSection,
            TeamReportWidget, TeamReportWidgetDataSource, Widget, WidgetDataSource,
        )

        def fuentes(modelo, widget, specs):
            for i, (slug, campos, agg, param) in enumerate(specs):
                modelo.objects.create(widget=widget, template=por_slug[slug], field_keys=campos,
                                      aggregation=agg, aggregation_param=param, sort_order=i)

        for dslug, secciones in PLAYER_LAYOUTS.items():
            depto = deptos[dslug]
            lay = DepartmentLayout.objects.create(department=depto, category=pe,
                                                  name=f"{depto.name} default")
            for i, (titulo, widgets) in enumerate(secciones):
                sec = LayoutSection.objects.create(layout=lay, title=titulo, sort_order=i)
                for j, w in enumerate(widgets):
                    obj = Widget.objects.create(section=sec, chart_type=w["chart"], title=w["title"],
                                                column_span=w.get("span", 12), sort_order=j,
                                                display_config=w.get("cfg", {}))
                    fuentes(WidgetDataSource, obj, w["src"])

        for orden, (dslug, nombre, slug, dias, secciones) in enumerate(TEAM_LAYOUTS):
            lay = TeamReportLayout.objects.create(
                department=deptos[dslug], category=pe, name=nombre, slug=slug, sort_order=orden,
                default_period_days=dias, is_active=True, scope="period")
            self._secciones_equipo(lay, secciones, fuentes)

        # Match report: U. de Chile's (layout + match selector), O'Higgins' metrics.
        src = TeamReportLayout.objects.filter(category__club=origen, scope="match").first()
        lay = TeamReportLayout.objects.create(
            department=None, category=pe, name=src.name if src else "Reporte de partido",
            slug=src.slug if src else "reporte-partido", is_active=True, scope="match",
            match_selector_config=src.match_selector_config if src else {})
        self._secciones_equipo(lay, MATCH_REPORT, fuentes)

        self.rep["layouts jugador"] = DepartmentLayout.objects.filter(category=pe).count()
        self.rep["layouts equipo"] = TeamReportLayout.objects.filter(category=pe).count()
        self._verificar_campos(pe)

    def _secciones_equipo(self, lay, secciones, fuentes) -> None:
        from dashboards.models import TeamReportSection, TeamReportWidget, TeamReportWidgetDataSource

        for i, (titulo, widgets) in enumerate(secciones):
            sec = TeamReportSection.objects.create(layout=lay, title=titulo, sort_order=i)
            for j, w in enumerate(widgets):
                obj = TeamReportWidget.objects.create(
                    section=sec, chart_type=w["chart"], title=w["title"],
                    column_span=w.get("span", 12), sort_order=j, display_config=w.get("cfg", {}))
                fuentes(TeamReportWidgetDataSource, obj, w["src"])

    def _verificar_campos(self, pe) -> None:
        """Every field a widget charts must exist in this club's data —
        a typo or a field the files never fill shows up here, not as a blank
        chart in front of the club."""
        from django.db import connection

        from dashboards.models import TeamReportWidgetDataSource, WidgetDataSource

        with connection.cursor() as cur:
            cur.execute("""
                SELECT r.template_id, k FROM exams_examresult r
                JOIN core_player p ON p.id = r.player_id,
                LATERAL jsonb_object_keys(r.result_data) k
                WHERE p.category_id = %s GROUP BY 1, 2""", [pe.id])
            claves = defaultdict(set)
            for tid, k in cur.fetchall():
                claves[tid].add(k)
        for modelo in (WidgetDataSource, TeamReportWidgetDataSource):
            for ds in modelo.objects.filter(widget__section__layout__category=pe).select_related(
                    "widget", "template"):
                faltan = [k for k in ds.field_keys if k not in claves[ds.template_id]]
                if faltan:
                    self.avisos.append(f"Widget «{ds.widget.title}»: {ds.template.slug} sin datos en {faltan}")

    def _refrescar_estado(self, pe) -> None:
        """What `bulk_create` skipped. Inline: a one-time load can't count on a
        worker picking the jobs up."""
        from dashboards.tasks import recompute_player_state

        for p in pe.players.all():
            recompute_player_state(str(p.id))
