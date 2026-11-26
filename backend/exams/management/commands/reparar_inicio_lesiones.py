"""Inicio de lesión = día de la lesión, no día en que se registró.

Hasta 2026-11 el episodio empezaba en la fecha de CARGA del primer registro,
aunque el formulario trajera `diagnosed_at` (la fecha de la lesión). Una
lesión del sábado cargada el lunes contaba desde el lunes: días perdidos de
menos y la barra en el lugar equivocado de los gráficos. Esto lleva
`started_at` a `diagnosed_at` del primer registro cuando es ANTERIOR a lo
guardado — nunca adelanta un inicio, ni lo pasa de su alta o disponibilidad.

    python manage.py reparar_inicio_lesiones            # plan
    python manage.py reparar_inicio_lesiones --commit
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from exams.episode_lifecycle import injury_start
from exams.models import Episode, ExamResult


class Command(BaseCommand):
    help = "Lleva el inicio de cada lesión a su fecha de lesión (diagnosed_at)."

    def add_arguments(self, parser):
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **opts):
        cambios = []
        for ep in (Episode.objects.filter(template__slug="lesiones")
                   .select_related("player", "template__department__club")):
            first = ExamResult.objects.filter(episode=ep).order_by("recorded_at", "created_at").first()
            if first is None:
                continue
            nuevo = injury_start(first.result_data, first.recorded_at)
            if nuevo >= ep.started_at:
                continue
            tope = min([x for x in (ep.ended_at, ep.available_at) if x] or [nuevo])
            if nuevo > tope:
                continue
            cambios.append((ep, nuevo))

        for ep, nuevo in cambios:
            self.stdout.write(
                f"[{ep.template.department.club.name}] {ep.player.first_name} {ep.player.last_name} · "
                f"{ep.title or 'Lesión'}: {timezone.localtime(ep.started_at):%d/%m/%Y} → {timezone.localtime(nuevo):%d/%m/%Y}")
        self.stdout.write(f"{len(cambios)} lesiones a corregir.")
        if not opts["commit"]:
            self.stdout.write(self.style.WARNING("Plan solamente. Usa --commit para aplicar."))
            return
        with transaction.atomic():
            for ep, nuevo in cambios:
                ep.started_at = nuevo
                ep.save(update_fields=["started_at", "updated_at"])
        self.stdout.write(self.style.SUCCESS(f"{len(cambios)} corregidas."))
