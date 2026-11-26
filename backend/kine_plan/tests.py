"""Planificación kinésica — Etapa 1.1/1.2: áreas, coordinación y maestro de ejercicios."""
from __future__ import annotations

import io
import json
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase

from api.auth import issue_token
from core.models import Club, Department, StaffMembership

from .excel import template_bytes
from .models import KineActivity, KineArea

User = get_user_model()


class KineBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = Club.objects.create(name="Universidad de Chile")
        Department.objects.create(club=cls.club, name="Kinesiológico", slug="kinesiologico")
        cls.maso_dept = Department.objects.create(club=cls.club, name="Masoterapia", slug="masoterapia")
        Department.objects.create(club=cls.club, name="Podología", slug="podologia")
        cls.coord = User.objects.create_user("coord", email="coord@x.cl", password="x", first_name="Diego")
        StaffMembership.objects.create(user=cls.coord, club=cls.club, all_departments=True)
        cls.maso = User.objects.create_user("maso", email="maso@x.cl", password="x")
        m = StaffMembership.objects.create(user=cls.maso, club=cls.club)
        m.departments.add(cls.maso_dept)
        call_command("kine_setup", "--club", "Universidad de Chile", "--coordinadores", "coord@x.cl",
                     "--commit", stdout=StringIO())
        cls.gym = KineArea.objects.get(club=cls.club, name="Gimnasio")
        cls.masoterapia = KineArea.objects.get(club=cls.club, name="Masoterapia")

    def client_for(self, user):
        return Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(user)[0]}")


class SetupAndPermissionsTests(KineBase):
    def test_default_areas_linked_to_departments(self):
        names = list(KineArea.objects.filter(club=self.club).values_list("name", flat=True))
        self.assertEqual(names, ["Gimnasio", "Clínica", "Cancha", "Recuperación", "Masoterapia", "Podología"])
        self.assertEqual(self.masoterapia.department, self.maso_dept)

    def test_setup_is_idempotent(self):
        call_command("kine_setup", "--club", "Universidad de Chile", "--commit", stdout=StringIO())
        self.assertEqual(KineArea.objects.filter(club=self.club).count(), 6)

    def test_coordinator_edits_everything_area_staff_only_its_department(self):
        meta = self.client_for(self.coord).get("/api/kine/meta").json()
        self.assertTrue(meta["can_coordinate"])
        self.assertEqual(len(meta["editable_area_ids"]), 6)
        meta = self.client_for(self.maso).get("/api/kine/meta").json()
        self.assertFalse(meta["can_coordinate"])
        self.assertEqual(meta["editable_area_ids"], [str(self.masoterapia.id)])

    def test_explicit_responsables_take_over_the_area(self):
        other = User.objects.create_user("otro", password="x")
        StaffMembership.objects.create(user=other, club=self.club)
        self.masoterapia.responsables.add(other)
        meta = self.client_for(self.maso).get("/api/kine/meta").json()
        self.assertEqual(meta["editable_area_ids"], [])
        self.assertEqual(self.client_for(other).get("/api/kine/meta").json()["editable_area_ids"],
                         [str(self.masoterapia.id)])

    def test_coordination_group_survives_role_change(self):
        from api.routers import MANAGED_ROLE_GROUPS
        self.assertNotIn("Coordinación kinésica", MANAGED_ROLE_GROUPS)


class ActivityMasterTests(KineBase):
    def body(self, **kw):
        return json.dumps({"name": "Nórdico excéntrico", "area_ids": [str(self.gym.id)], "kind": "series",
                           "sets": 3, "reps": "6", "load_unit": "peso corporal", **kw})

    def test_coordinator_creates_and_edits(self):
        c = self.client_for(self.coord)
        r = c.post("/api/kine/activities", data=self.body(media_url="youtu.be/x"), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        a = r.json()
        self.assertEqual(a["media_url"], "https://youtu.be/x")
        r = c.patch(f"/api/kine/activities/{a['id']}", data=self.body(sets=4, is_active=False),
                    content_type="application/json")
        self.assertEqual((r.json()["sets"], r.json()["is_active"]), (4, False))
        # Desactivado: no aparece por defecto, sí con include_inactive.
        self.assertEqual(c.get("/api/kine/activities").json()["activities"], [])
        self.assertEqual(len(c.get("/api/kine/activities?include_inactive=true").json()["activities"]), 1)

    def test_duplicate_name_is_refused(self):
        c = self.client_for(self.coord)
        c.post("/api/kine/activities", data=self.body(), content_type="application/json")
        r = c.post("/api/kine/activities", data=self.body(name="nórdico EXCÉNTRICO"), content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_non_coordinator_reads_but_cannot_write(self):
        c = self.client_for(self.maso)
        self.assertEqual(c.get("/api/kine/activities").status_code, 200)
        r = c.post("/api/kine/activities", data=self.body(), content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def _xlsx(self, rows):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(template_bytes(["Gimnasio", "Masoterapia"])))
        ws = wb["Ejercicios"]
        for i, r in enumerate(rows, start=3):
            for j, v in enumerate(r, start=1):
                ws.cell(row=i, column=j, value=v)
        buf = io.BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("m.xlsx", buf.getvalue())

    def test_import_preview_then_commit_and_upsert(self):
        c = self.client_for(self.coord)
        rows = [
            ["Nórdico excéntrico", "Gimnasio", "series", "Isquiotibiales", "prevención, fuerza", 3, 6, None, None,
             "peso corporal", 90],
            ["Masaje de descarga", "Masoterapia", "tiempo", "", "", None, None, 20],
        ]
        r = c.post("/api/kine/activities/import", data={"file": self._xlsx(rows)})
        out = r.json()
        self.assertEqual((out["create"], out["update"], out["errors"], out["committed"]), (2, 0, 0, False))
        self.assertEqual(KineActivity.objects.count(), 0)  # vista previa: no escribe
        r = c.post("/api/kine/activities/import?commit=true", data={"file": self._xlsx(rows)})
        self.assertTrue(r.json()["committed"])
        a = KineActivity.objects.get(name="Nórdico excéntrico")
        self.assertEqual((a.sets, a.reps, a.rest_sec, a.tags), (3, "6", 90, ["prevención", "fuerza"]))
        self.assertEqual(list(a.areas.values_list("name", flat=True)), ["Gimnasio"])
        # Re-importar con cambios actualiza, no duplica. El EJEMPLO no se importa.
        rows[0][5] = 4
        r = c.post("/api/kine/activities/import?commit=true", data={"file": self._xlsx(rows)})
        self.assertEqual((r.json()["update"], KineActivity.objects.count()), (2, 2))
        self.assertEqual(KineActivity.objects.get(name="Nórdico excéntrico").sets, 4)

    def test_import_with_errors_reports_rows_and_writes_nothing(self):
        c = self.client_for(self.coord)
        rows = [["Algo", "Natación", "series"], ["Otro", "Gimnasio", "rutina"]]
        out = c.post("/api/kine/activities/import", data={"file": self._xlsx(rows)}).json()
        self.assertEqual(out["errors"], 2)
        self.assertIn("área «Natación» no existe", out["rows"][0]["errors"])
        r = c.post("/api/kine/activities/import?commit=true", data={"file": self._xlsx(rows)})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(KineActivity.objects.count(), 0)

    def test_the_club_template_imports(self):
        """La planilla que se mandó al club (Plantilla_Maestro_Ejercicios_Kine.xlsx) es legible:
        mismos encabezados (con *), filas EJEMPLO ignoradas."""
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Ejercicios"
        ws.append(["Nombre *", "Área *", "Tipo de prescripción *", "Región / grupo muscular"])
        ws.append(["EJEMPLO · Nórdico excéntrico", "Gimnasio", "series", "Isquios"])
        ws.append(["Copenhague", "Gimnasio", "series", "Aductores"])
        buf = io.BytesIO()
        wb.save(buf)
        out = self.client_for(self.coord).post(
            "/api/kine/activities/import", data={"file": SimpleUploadedFile("c.xlsx", buf.getvalue())}).json()
        self.assertEqual([r["name"] for r in out["rows"]], ["Copenhague"])
