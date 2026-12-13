"""Carga el maestro de ejercicios desde la planilla revisada
(Maestro_kine_propuesto_UCH.xlsx, armada desde las hojas de sesión de la
bitácora). Dry-run por defecto.

    manage.py import_kine_master --club "Universidad de Chile" --file maestro.xlsx
    manage.py import_kine_master --club "Universidad de Chile" --file maestro.xlsx --commit

Columnas: Etapa · Nombre propuesto · Tipo · Series · Reps / tiempo · Carga ·
Pausa · Indicaciones · Etiquetas · [Categoría] · … · Decisión · Comentario.
Sin Categoría (o vacía) se usa la sugerida por área, etiquetas y nombre.

* Etapa → área: "Clínica (Pre-Sesión)" y "Clínica (Post-Sesión)" son el área
  Clínica; Gimnasio y Cancha, las suyas.
* Decisión: Mantener (o vacía) carga; Renombrar usa el Comentario como nombre;
  Eliminar y Fusionar con otro se omiten.
* Un ejercicio que ya existe (mismo nombre) se actualiza, no se duplica.
"""
from __future__ import annotations

import re
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from kine_plan.categories import suggest

AREA_OF = {"clínica (pre-sesión)": "Clínica", "clínica (post-sesión)": "Clínica", "clínica": "Clínica",
           "gimnasio": "Gimnasio", "cancha": "Cancha", "recuperación": "Recuperación"}


def _int(v) -> int | None:
    m = re.search(r"\d+", str(v or ""))
    return int(m.group()) if m else None


def _minutes(v) -> Decimal | None:
    """'10 min.' → 10; '14 min' → 14. Sin 'min' → None."""
    s = str(v or "").lower()
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*min", s)
    return Decimal(m.group(1).replace(",", ".")) if m else None


def _load(v) -> tuple[Decimal | None, str, str]:
    """'100 Kg' → (100, 'kg', ''); 'Banda morada' → (None, '', 'Banda morada')."""
    s = str(v or "").strip()
    if not s:
        return None, "", ""
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(kg|kgs)?", s, re.I)
    if m:
        return Decimal(m.group(1).replace(",", ".")), "kg" if m.group(2) else "", ""
    return None, "", s[:60]


def _rest(v) -> int | None:
    s = str(v or "").strip().lower()
    n = _int(s)
    if n is None:
        return None
    return n * 60 if "min" in s or "'" in s.replace('"', "") else n


class Command(BaseCommand):
    help = "Carga el maestro de ejercicios kinésicos desde la planilla revisada."

    def add_arguments(self, parser):
        parser.add_argument("--club", required=True)
        parser.add_argument("--file", required=True)
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **opts):
        from openpyxl import load_workbook

        from core.models import Club
        from kine_plan.models import KineActivity, KineArea

        club = Club.objects.filter(name=opts["club"]).first()
        if club is None:
            raise CommandError(f"No existe el club {opts['club']!r}.")
        areas = {a.name: a for a in KineArea.objects.filter(club=club)}
        ws = load_workbook(opts["file"], data_only=True).worksheets[0]
        head = [str(c.value or "").strip().lower() for c in ws[1]]

        def col(row, name):
            i = next((k for k, h in enumerate(head) if h.startswith(name)), None)
            return row[i] if i is not None and i < len(row) else None

        created = updated = skipped = 0
        errors = []
        with transaction.atomic():
            for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                name = str(col(row, "nombre") or "").strip()
                if not name:
                    continue
                decision = str(col(row, "decisión") or "Mantener").strip().lower()
                if decision.startswith(("elimin", "fusion")):
                    skipped += 1
                    continue
                if decision.startswith("renombr"):
                    name = str(col(row, "comentario") or "").strip() or name
                area = areas.get(AREA_OF.get(str(col(row, "etapa") or "").strip().lower(), ""))
                if area is None:
                    errors.append(f"fila {n}: etapa {col(row, 'etapa')!r} sin área")
                    continue
                kind = str(col(row, "tipo") or "series").strip().lower()
                reps = str(col(row, "reps") or "").strip()
                dur = _minutes(reps) if kind == "tiempo" else None
                if kind == "tiempo" and dur is None:
                    kind = "series"  # '20"' por serie: va como series × tiempo
                load, unit, load_text = _load(col(row, "carga"))
                tags = [t.strip() for t in str(col(row, "etiquetas") or "").split(",") if t.strip()]
                category = (" ".join(str(col(row, "categoría") or "").split())[:60]
                            or suggest(name, tags, [area.name]))
                data = dict(
                    kind=kind if kind in ("series", "tiempo", "tarea") else "series",
                    sets=_int(col(row, "series")) if kind == "series" else None,
                    reps="" if dur is not None else reps[:20],
                    duration_min=dur, load=load, load_unit=unit, load_text=load_text,
                    rest_sec=_rest(col(row, "pausa")),
                    instructions=str(col(row, "indicaciones") or "").strip(),
                    tags=tags, category=category,
                    is_active=True,
                )
                a = KineActivity.objects.filter(club=club, name__iexact=name).first()
                if a is None:
                    a = KineActivity.objects.create(club=club, name=name[:120], **data)
                    created += 1
                else:
                    for k, v in data.items():
                        setattr(a, k, v)
                    a.save()
                    updated += 1
                a.areas.add(area)
            if errors:
                raise CommandError("\n".join(errors))
            if not opts["commit"]:
                transaction.set_rollback(True)
        self.stdout.write(f"{'COMMIT' if opts['commit'] else 'DRY-RUN'} · {club.name}: "
                          f"{created} nuevos, {updated} actualizados, {skipped} omitidos")
