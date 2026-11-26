"""Inventario de medicinas: lo entregado en el período, por medicamento."""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from api.auth import issue_token
from core.models import Category, Club, Department, Player, StaffMembership
from exams.models import ExamResult, ExamTemplate

User = get_user_model()


class InventoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = Club.objects.create(name="Universidad de Chile")
        dept = Department.objects.create(club=cls.club, name="Médico", slug="medico")
        cls.cat = Category.objects.create(club=cls.club, name="Primer Equipo")
        cls.cat.departments.add(dept)
        call_command("seed_medicacion_template", "--create-if-missing", "--club", "Universidad de Chile", verbosity=0)
        cls.t = ExamTemplate.objects.get(slug="medicacion")
        cls.t.applicable_categories.add(cls.cat)
        cls.p1 = Player.objects.create(category=cls.cat, first_name="A", last_name="Uno")
        cls.p2 = Player.objects.create(category=cls.cat, first_name="B", last_name="Dos")
        cls.otra = Category.objects.create(club=cls.club, name="Sub 21")
        cls.p3 = Player.objects.create(category=cls.otra, first_name="C", last_name="Tres")

    def setUp(self):
        u = User.objects.create_superuser("root", "r@x.com", "x")
        m = StaffMembership.objects.create(user=u, club=self.club, all_departments=True)
        m.categories.add(self.cat, self.otra)
        self.c = Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(u)[0]}")
        self.hoy = timezone.localdate()

    def med(self, p, hace, **data):
        ExamResult.objects.create(player=p, template=self.t, recorded_at=timezone.now() - timedelta(days=hace),
                                  result_data={"fecha_inicio": (self.hoy - timedelta(days=hace)).isoformat(), **data})

    def get(self, **params):
        r = self.c.get("/api/inventario/medicinas", {"category_id": str(self.cat.id), **params})
        self.assertEqual(r.status_code, 200, r.content[:300])
        return r.json()

    def test_sums_quantity_by_drug_and_presentation(self):
        self.med(self.p1, 2, medicamento="Paracetamol", cantidad=14, presentacion="Comprimido")
        self.med(self.p2, 5, medicamento="Paracetamol", cantidad=10, presentacion="Comprimido")
        self.med(self.p2, 5, medicamento="Ketoprofeno", cantidad=1, presentacion="Ampolla")
        out = self.get()
        top = out["items"][0]
        self.assertEqual((top["medicamento"], top["presentacion"], top["cantidad"], top["prescripciones"], top["jugadores"]),
                         ("Paracetamol", "Comprimido", 24, 2, 2))
        self.assertEqual(out["total"]["prescripciones"], 3)
        self.assertEqual({p["nombre"]: p["unidades"] for p in out["por_jugador"]}, {"A Uno": 14, "B Dos": 11})

    def test_records_without_quantity_count_as_prescriptions_not_zero(self):
        self.med(self.p1, 1, medicamento="Celecoxib", dosis="200 mg")
        out = self.get()
        self.assertEqual(out["items"][0]["cantidad"], None)
        self.assertEqual(out["items"][0]["sin_cantidad"], 1)
        self.assertEqual(out["total"]["sin_cantidad"], 1)

    def test_period_player_and_category_filters(self):
        self.med(self.p1, 2, medicamento="Paracetamol", cantidad=14, presentacion="Comprimido")
        self.med(self.p1, 60, medicamento="Paracetamol", cantidad=99, presentacion="Comprimido")  # fuera de 30 días
        self.med(self.p2, 3, medicamento="Ketoprofeno", cantidad=1, presentacion="Ampolla")
        self.med(self.p3, 1, medicamento="Paracetamol", cantidad=50, presentacion="Comprimido")  # otra categoría
        out = self.get()
        self.assertEqual(sum(i["cantidad"] or 0 for i in out["items"]), 15)
        solo = self.get(jugador=str(self.p2.id))
        self.assertEqual([i["medicamento"] for i in solo["items"]], ["Ketoprofeno"])
        largo = self.get(desde=(self.hoy - timedelta(days=90)).isoformat())
        self.assertEqual(largo["items"][0]["cantidad"], 113)

    def test_wada_flag_is_reported(self):
        field = next(f for f in self.t.config_schema["fields"] if f["key"] == "medicamento")
        prohibido = next(o for o, r in field["option_risk"].items() if r == "PROHIBIDO")
        self.med(self.p1, 1, medicamento=prohibido, cantidad=1, presentacion="Ampolla")
        self.assertEqual(self.get()["items"][0]["wada"], "PROHIBIDO")

    def test_requires_permission(self):
        u = User.objects.create_user("lector", password="x")
        StaffMembership.objects.create(user=u, club=self.club, all_departments=True).categories.add(self.cat)
        c = Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(u)[0]}")
        r = c.get("/api/inventario/medicinas", {"category_id": str(self.cat.id)})
        self.assertEqual(r.status_code, 403)
