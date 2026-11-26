"""Lesiones: "Días de baja", "Partidos perdidos" y "Severidad" salen del formulario.

Desde 2026-11 se CALCULAN desde las fechas (`exams.injury_metrics`) y ninguna
pantalla lee lo que se tipea ahí. Pedirlos confundiría: el médico escribiría un
número que no aparece en ningún lado.

Se OCULTAN (`form_hidden`), no se borran de la plantilla: los registros
anteriores conservan sus valores para exportar y auditar. "Severidad" deja de
ser obligatoria —un campo oculto obligatorio no se podría completar—.

    python manage.py lesiones_campos_calculados            # plan
    python manage.py lesiones_campos_calculados --commit
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from exams.models import ExamTemplate

CALCULADOS = ("severity", "dias_perdidos", "partidos_perdidos")


def hide_computed(fields: list[dict]) -> list[str]:
    """Marca los campos en el lugar. Devuelve las claves que cambiaron."""
    cambios = []
    for f in fields:
        if isinstance(f, dict) and f.get("key") in CALCULADOS:
            if not f.get("form_hidden") or f.get("required"):
                f["form_hidden"] = True
                f["required"] = False
                cambios.append(f["key"])
    return cambios


class Command(BaseCommand):
    help = "Oculta del formulario de Lesiones los campos que ahora se calculan."

    def add_arguments(self, parser):
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **opts):
        with transaction.atomic():
            for t in ExamTemplate.objects.filter(slug="lesiones", is_active_version=True).select_related(
                    "department__club"):
                schema = dict(t.config_schema or {})
                fields = [dict(f) for f in schema.get("fields") or []]
                cambios = hide_computed(fields)
                label = f"[{t.department.club.name}] {t.name}"
                if not cambios:
                    self.stdout.write(f"{label}: ya está al día.")
                    continue
                self.stdout.write(f"{label}: oculta {', '.join(cambios)}")
                if opts["commit"]:
                    schema["fields"] = fields
                    t.config_schema = schema
                    t.save(update_fields=["config_schema", "updated_at"])
                    t.rebuild_template_fields()
        if not opts["commit"]:
            self.stdout.write(self.style.WARNING("Plan solamente. Usa --commit para aplicar."))
