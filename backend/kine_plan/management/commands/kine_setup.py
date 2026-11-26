"""Deja un club listo para la planificación kinésica.

  * Áreas por defecto ligadas a su departamento (si no existen):
      Gimnasio, Clínica, Cancha, Recuperación → Kinesiológico
      Masoterapia → Masoterapia · Podología → Podología
  * Grupo "Coordinación kinésica": todos los permisos de `kine_plan` +
    `coordinate` (ver y editar todas las áreas, maestro, protocolos y áreas).
    Es un grupo EXTRA: no reemplaza el rol del usuario (Editor, Administrador…).
  * `--coordinadores email1,email2`: los agrega a ese grupo.

    python manage.py kine_setup --club "Universidad de Chile"                 # plan
    python manage.py kine_setup --club "Universidad de Chile" --coordinadores a@x.cl,b@y.cl --commit
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Club, Department
from kine_plan.models import KineArea

GROUP = "Coordinación kinésica"

AREAS = [
    # (nombre, color, slug del departamento)
    ("Gimnasio", "#4f46e5", "kinesiologico"),
    ("Clínica", "#0891b2", "kinesiologico"),
    ("Cancha", "#16a34a", "kinesiologico"),
    ("Recuperación", "#0d9488", "kinesiologico"),
    ("Masoterapia", "#c026d3", "masoterapia"),
    ("Podología", "#ea580c", "podologia"),
]


def _dept(club, slug_or_name):
    qs = Department.objects.filter(club=club)
    return qs.filter(slug=slug_or_name).first() or qs.filter(name__iexact=slug_or_name).first()


def ensure_group() -> Group:
    group, _ = Group.objects.get_or_create(name=GROUP)
    group.permissions.set(Permission.objects.filter(content_type__app_label="kine_plan"))
    return group


class Command(BaseCommand):
    help = "Áreas kinésicas por defecto + grupo Coordinación kinésica."

    def add_arguments(self, parser):
        parser.add_argument("--club", required=True)
        parser.add_argument("--coordinadores", default="", help="Emails separados por coma.")
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **opts):
        club = Club.objects.filter(name=opts["club"]).first()
        if club is None:
            raise CommandError(f"No existe el club {opts['club']!r}.")
        User = get_user_model()
        emails = [e.strip().lower() for e in opts["coordinadores"].split(",") if e.strip()]
        users = list(User.objects.filter(email__in=emails))
        missing = set(emails) - {u.email.lower() for u in users}
        if missing:
            raise CommandError(f"No encontré estos usuarios: {', '.join(sorted(missing))}")

        with transaction.atomic():
            for i, (name, color, dslug) in enumerate(AREAS):
                exists = KineArea.objects.filter(club=club, name=name).exists()
                dept = _dept(club, dslug)
                self.stdout.write(f"Área {name}: {'ya existe' if exists else 'nueva'}"
                                  f" · depto {dept.name if dept else '—'}")
                if opts["commit"] and not exists:
                    KineArea.objects.create(club=club, name=name, color=color, department=dept, sort_order=i)
            self.stdout.write(f"Grupo «{GROUP}» con todos los permisos de planificación kinésica.")
            for u in users:
                self.stdout.write(f"  + coordinación: {u.get_full_name() or u.username}")
            if opts["commit"]:
                group = ensure_group()
                for u in users:
                    u.groups.add(group)
            else:
                self.stdout.write(self.style.WARNING("Plan solamente. Usa --commit para aplicar."))
