"""Medicación → tablero por jugador + cantidad entregada y presentación.

Cambia la plantilla EN SU LUGAR y sólo suma: agrega los dos campos después de
"Dosis / posología" si faltan y pone el tablero como forma de carga principal
(el formulario individual sigue disponible). No toca la lista de medicamentos
ni su metadata WADA —el club pudo haberla editado—, por eso no se re-ejecuta
`seed_medicacion_template`, que la reconstruye desde el código.

Los registros anteriores quedan sin cantidad: el inventario los cuenta como
"prescripciones sin cantidad", no como cero.

    python manage.py medicacion_tablero            # plan
    python manage.py medicacion_tablero --commit
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from exams.models import ExamTemplate

PRESENTACIONES = ["Comprimido", "Cápsula", "Ampolla", "Sobre", "Frasco / gotas",
                  "Tubo / crema", "Inhalador", "Unidad"]

CANTIDAD = {
    "key": "cantidad",
    "label": "Cantidad entregada",
    "type": "number",
    "group": "Medicamento",
    "min": 0,
    "placeholder": "Ej: 14",
}
PRESENTACION = {
    "key": "presentacion",
    "label": "Presentación",
    "type": "categorical",
    "group": "Medicamento",
    "options": PRESENTACIONES,
    "option_labels": {p: p for p in PRESENTACIONES},
}

BOARD = {
    "title_field": "medicamento",
    "detail_fields": ["cantidad", "presentacion"],
    "risk_field": "medicamento",
    "start_field": "fecha_inicio",
    "end_field": "fecha_fin",
    "open_ended_days": 14,
}


def upgraded(template: ExamTemplate) -> tuple[dict, dict, list[str]]:
    """(config_schema, input_config, cambios) — sin guardar."""
    schema = dict(template.config_schema or {})
    fields = list(schema.get("fields") or [])
    keys = [f.get("key") for f in fields if isinstance(f, dict)]
    changes = []
    anchor = keys.index("dosis") + 1 if "dosis" in keys else len(fields)
    for f in (CANTIDAD, PRESENTACION):
        if f["key"] not in keys:
            fields.insert(anchor, dict(f))
            changes.append(f"+ campo {f['key']}")
        anchor = [x.get("key") for x in fields].index(f["key"]) + 1
    schema["fields"] = fields

    cfg = dict(template.input_config or {})
    modes = list(cfg.get("input_modes") or ["single"])
    if ExamTemplate.MODE_BOARD not in modes:
        modes = [ExamTemplate.MODE_BOARD, *modes]
        changes.append("+ modo tablero")
    if "single" not in modes:
        modes.append("single")
    if cfg.get("default_input_mode") != ExamTemplate.MODE_BOARD:
        changes.append("tablero por defecto")
    if cfg.get("board") != BOARD:
        changes.append("config tablero")
    cfg.update({"input_modes": modes, "default_input_mode": ExamTemplate.MODE_BOARD, "board": BOARD})
    return schema, cfg, changes


class Command(BaseCommand):
    help = "Medicación: tablero por jugador + campos Cantidad entregada y Presentación."

    def add_arguments(self, parser):
        parser.add_argument("--commit", action="store_true")
        parser.add_argument("--slug", default="medicacion")

    def handle(self, *args, **opts):
        templates = ExamTemplate.objects.filter(slug=opts["slug"], is_active_version=True).select_related(
            "department__club")
        if not templates:
            self.stdout.write("No hay plantillas con ese slug.")
            return
        with transaction.atomic():
            for t in templates:
                schema, cfg, changes = upgraded(t)
                label = f"[{t.department.club.name}] {t.name}"
                if not changes:
                    self.stdout.write(f"{label}: ya está al día.")
                    continue
                self.stdout.write(f"{label}: {', '.join(changes)}")
                if opts["commit"]:
                    t.config_schema, t.input_config = schema, cfg
                    t.full_clean()
                    t.save(update_fields=["config_schema", "input_config", "updated_at"])
                    t.rebuild_template_fields()
        if not opts["commit"]:
            self.stdout.write(self.style.WARNING("Plan solamente. Usa --commit para aplicar."))
