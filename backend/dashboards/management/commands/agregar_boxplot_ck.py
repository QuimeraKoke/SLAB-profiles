"""Agrega el boxplot de CK a la sección "CK del plantel" de cada layout Médico.

Pedido de U. de Chile (2026-11): ver la CK de cada jugador contra SU propia
historia del período, con la última toma destacada. Se ubica justo después del
gráfico de CK que ya existe en la sección (el de la última toma por jugador).
Idempotente: si la sección ya tiene un boxplot de CK, no hace nada.

    python manage.py agregar_boxplot_ck            # plan
    python manage.py agregar_boxplot_ck --commit
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F

from dashboards.models import (
    Aggregation, ChartType, TeamReportWidget, TeamReportWidgetDataSource,
)

TITLE = "CK — historia del período y última toma"
DESCRIPTION = ("Cada caja es lo habitual del jugador en el período; el punto oscuro es su última "
               "toma. Un punto sobre la caja = CK más alta que lo suyo.")


class Command(BaseCommand):
    help = "Agrega el boxplot de CK (historia + última toma) a los layouts Médico."

    def add_arguments(self, parser):
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **opts):
        # Sólo la sección de CK del layout ("CK del plantel"), no "Mis
        # gráficos" ni otras donde alguien haya puesto un gráfico de CK suelto.
        anchors = (TeamReportWidgetDataSource.objects
                   .filter(template__slug="ck", widget__section__layout__department__slug="medico",
                           widget__section__layout__scope="period",
                           widget__section__title__icontains="ck")
                   .exclude(widget__chart_type=ChartType.TEAM_BOXPLOT.value)
                   .select_related("template", "widget__section__layout__category",
                                   "widget__section__layout__department__club")
                   .order_by("widget__section_id", "widget__sort_order"))
        done_sections = set()
        done_layouts = set()
        with transaction.atomic():
            for ds in anchors:
                w = ds.widget
                sec = w.section
                L = sec.layout
                if sec.pk in done_sections or L.pk in done_layouts or not (ds.field_keys or []):
                    continue
                done_sections.add(sec.pk)
                done_layouts.add(L.pk)
                label = f"[{L.department.club.name}] {L.category.name} · {L.name} › {sec.title}"
                exists = TeamReportWidgetDataSource.objects.filter(
                    widget__section=sec, widget__chart_type=ChartType.TEAM_BOXPLOT.value,
                    template__slug="ck").exists()
                if exists:
                    self.stdout.write(f"{label}: ya tiene el boxplot.")
                    continue
                self.stdout.write(f"{label}: + boxplot de CK (después de «{w.title}»)")
                if not opts["commit"]:
                    continue
                TeamReportWidget.objects.filter(section=sec, sort_order__gt=w.sort_order).update(
                    sort_order=F("sort_order") + 1)
                nuevo = TeamReportWidget.objects.create(
                    section=sec, chart_type=ChartType.TEAM_BOXPLOT.value, title=TITLE,
                    description=DESCRIPTION, column_span=12, sort_order=w.sort_order + 1,
                    display_config={"sort": "name"})
                TeamReportWidgetDataSource.objects.create(
                    widget=nuevo, template=ds.template, field_keys=[ds.field_keys[0]],
                    aggregation=Aggregation.ALL)
        if not opts["commit"]:
            self.stdout.write(self.style.WARNING("Plan solamente. Usa --commit para aplicar."))
