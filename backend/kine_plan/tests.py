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


class AreasAndProtocolsTests(KineBase):
    def setUp(self):
        self.nordico = KineActivity.objects.create(club=self.club, name="Nórdico excéntrico", kind="series",
                                                   sets=3, reps="6", load_unit="peso corporal")
        self.nordico.areas.add(self.gym)
        self.masaje = KineActivity.objects.create(club=self.club, name="Masaje de descarga", kind="tiempo",
                                                  duration_min=20)
        self.masaje.areas.add(self.masoterapia)

    def proto(self, **kw):
        return json.dumps({"name": "Prevención isquios", "area_id": str(self.gym.id), "when": "MD-4 y MD-3",
                           "items": [{"activity_id": str(self.nordico.id), "sets": 3, "reps": "6"}], **kw})

    def test_coordinator_sets_area_responsables(self):
        c = self.client_for(self.coord)
        staff = c.get("/api/kine/staff").json()["staff"]
        self.assertIn(self.maso.id, [s["id"] for s in staff])
        r = c.patch(f"/api/kine/areas/{self.masoterapia.id}", data=json.dumps({
            "name": "Masoterapia", "color": "#c026d3", "department_id": str(self.maso_dept.id),
            "responsable_ids": [self.maso.id]}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual([x["id"] for x in r.json()["responsables"]], [self.maso.id])

    def test_area_staff_cannot_configure_areas(self):
        r = self.client_for(self.maso).patch(f"/api/kine/areas/{self.masoterapia.id}", data=json.dumps({
            "name": "X", "responsable_ids": []}), content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_responsable_must_belong_to_the_club(self):
        outsider = User.objects.create_user("fuera", password="x")
        r = self.client_for(self.coord).patch(f"/api/kine/areas/{self.gym.id}", data=json.dumps({
            "name": "Gimnasio", "responsable_ids": [outsider.id]}), content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_protocol_create_update_keeps_item_order(self):
        c = self.client_for(self.coord)
        p = c.post("/api/kine/protocols", data=self.proto(), content_type="application/json").json()
        self.assertEqual([i["activity_name"] for i in p["items"]], ["Nórdico excéntrico"])
        cope = KineActivity.objects.create(club=self.club, name="Copenhague", kind="series")
        cope.areas.add(self.gym)
        r = c.patch(f"/api/kine/protocols/{p['id']}", data=self.proto(items=[
            {"activity_id": str(cope.id), "sets": 3, "reps": "8"},
            {"activity_id": str(self.nordico.id), "sets": 4, "reps": "5"}]), content_type="application/json")
        items = r.json()["items"]
        self.assertEqual([(i["activity_name"], i["sets"]) for i in items], [("Copenhague", 3), ("Nórdico excéntrico", 4)])

    def test_area_staff_edits_protocols_only_of_its_area(self):
        c = self.client_for(self.maso)
        r = c.post("/api/kine/protocols", data=self.proto(), content_type="application/json")
        self.assertEqual(r.status_code, 403)  # Gimnasio no es suya
        r = c.post("/api/kine/protocols", data=json.dumps({
            "name": "Recuperación MD+1", "area_id": str(self.masoterapia.id),
            "items": [{"activity_id": str(self.masaje.id), "duration_min": 20}]}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content[:300])

    def test_protocol_needs_items_and_unique_name(self):
        c = self.client_for(self.coord)
        self.assertEqual(c.post("/api/kine/protocols", data=self.proto(items=[]),
                                content_type="application/json").status_code, 400)
        c.post("/api/kine/protocols", data=self.proto(), content_type="application/json")
        self.assertEqual(c.post("/api/kine/protocols", data=self.proto(name="prevención ISQUIOS"),
                                content_type="application/json").status_code, 400)


class WeekBase(KineBase):
    """Datos comunes de la semana (sin tests propios)."""

    def setUp(self):
        from datetime import date, datetime, timedelta
        from django.utils import timezone

        from core.models import Category, Player
        from events.models import Event

        from .models import KineProtocol, KineProtocolItem

        self.cat = Category.objects.create(club=self.club, name="Primer Equipo")
        self.p1 = Player.objects.create(category=self.cat, first_name="Ana", last_name="Uno")
        self.p2 = Player.objects.create(category=self.cat, first_name="Beto", last_name="Dos")
        from core.models import StaffMembership
        for m in StaffMembership.objects.filter(user__in=[self.coord, self.maso]):
            m.all_categories = True
            m.save()
        self.monday = date(2026, 11, 23)
        # Partido el sábado 28 → jueves MD-2, viernes MD-1, domingo MD+1.
        Event.objects.create(club=self.club, department=self.maso_dept, event_type=Event.TYPE_MATCH,
                             title="U. de Chile vs Colo-Colo", category=self.cat, scope=Event.SCOPE_CATEGORY,
                             starts_at=timezone.make_aware(datetime(2026, 11, 28, 17, 0)))
        self.nordico = KineActivity.objects.create(club=self.club, name="Nórdico", kind="series", sets=3, reps="6")
        self.cope = KineActivity.objects.create(club=self.club, name="Copenhague", kind="series", sets=3, reps="8")
        self.masaje = KineActivity.objects.create(club=self.club, name="Masaje", kind="tiempo", duration_min=20)
        self.proto = KineProtocol.objects.create(club=self.club, area=self.gym, name="Prevención isquios")
        KineProtocolItem.objects.create(protocol=self.proto, activity=self.nordico, order=0, sets=3, reps="6")
        KineProtocolItem.objects.create(protocol=self.proto, activity=self.cope, order=1, sets=3, reps="8")
        self.c = self.client_for(self.coord)

    def week(self, client=None, start="2026-11-25"):
        r = (client or self.c).get(f"/api/kine/week?category_id={self.cat.id}&start={start}")
        self.assertEqual(r.status_code, 200, r.content[:300])
        return r.json()

    def post(self, client=None, **kw):
        body = {"category_id": str(self.cat.id), "player_ids": [str(self.p1.id)], "dates": ["2026-11-24"],
                "area_id": str(self.gym.id), **kw}
        return (client or self.c).post("/api/kine/tasks", data=json.dumps(body), content_type="application/json")



class WeekTests(WeekBase):
    """1.4 — la semana: días con MD, planificar (suelto y por protocolo), editar, copiar."""

    def test_week_days_carry_md_labels_from_matches(self):
        w = self.week()
        self.assertEqual(w["start"], "2026-11-23")  # cualquier día → su lunes
        md = {d["date"]: d["md"] for d in w["days"]}
        self.assertEqual((md["2026-11-26"], md["2026-11-27"], md["2026-11-28"], md["2026-11-29"]),
                         ("MD-2", "MD-1", "MD", "MD+1"))
        self.assertIn("Colo-Colo", [d for d in w["days"] if d["date"] == "2026-11-28"][0]["match"])
        self.assertEqual(len(w["players"]), 2)

    def test_apply_protocol_to_several_players_and_days(self):
        r = self.post(player_ids=[str(self.p1.id), str(self.p2.id)], dates=["2026-11-24", "2026-11-25"],
                      protocol_id=str(self.proto.id))
        self.assertEqual(r.json()["created"], 4)
        w = self.week()
        self.assertEqual(len(w["tasks"]), 4)
        t = w["tasks"][0]
        self.assertEqual([(i["activity_name"], i["sets"], i["reps"]) for i in t["items"]],
                         [("Nórdico", 3, "6"), ("Copenhague", 3, "8")])
        self.assertEqual(t["protocol"]["name"], "Prevención isquios")
        self.assertIsNone(t["progress"])  # sin registro ≠ 0 %

    def test_adjust_one_player_without_touching_the_others(self):
        self.post(player_ids=[str(self.p1.id), str(self.p2.id)], protocol_id=str(self.proto.id))
        tasks = self.week()["tasks"]
        t1 = next(t for t in tasks if t["player_id"] == str(self.p1.id))
        r = self.c.patch(f"/api/kine/tasks/{t1['id']}", data=json.dumps({"objective": "carga reducida", "items": [
            {"activity_id": str(self.nordico.id), "sets": 2, "reps": "6"}]}), content_type="application/json")
        self.assertEqual(r.json()["items"][0]["sets"], 2)
        t2 = next(t for t in self.week()["tasks"] if t["player_id"] == str(self.p2.id))
        self.assertEqual(t2["items"][0]["sets"], 3)

    def test_area_staff_only_plans_and_sees_its_area(self):
        maso = self.client_for(self.maso)
        self.assertEqual(self.post(client=maso).status_code, 403)  # Gimnasio
        r = self.post(client=maso, area_id=str(self.masoterapia.id),
                      items=[{"activity_id": str(self.masaje.id), "duration_min": 20}])
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.post(protocol_id=str(self.proto.id))  # la coordinación agrega gimnasio
        self.assertEqual([t["area"]["name"] for t in self.week(client=maso)["tasks"]], ["Masoterapia"])
        self.assertEqual(len(self.week()["tasks"]), 2)

    def test_task_needs_items_and_valid_player(self):
        self.assertEqual(self.post().status_code, 400)
        from core.models import Category, Player
        other = Player.objects.create(category=Category.objects.create(club=self.club, name="Sub 20"),
                                      first_name="X", last_name="Y")
        self.assertEqual(self.post(player_ids=[str(other.id)], protocol_id=str(self.proto.id)).status_code, 400)

    def test_copy_week_without_execution_and_without_duplicates(self):
        from .models import KineTask, KineTaskItem
        self.post(player_ids=[str(self.p1.id)], dates=["2026-11-24"], protocol_id=str(self.proto.id))
        KineTaskItem.objects.update(done_reps=[6, 6, 6])
        KineTask.objects.update(status="done")
        body = json.dumps({"category_id": str(self.cat.id), "from_start": "2026-11-23", "to_start": "2026-11-30"})
        r = self.c.post("/api/kine/week/copy", data=body, content_type="application/json")
        self.assertEqual(r.json(), {"created": 1, "skipped": 0})
        nt = self.week(start="2026-12-01")["tasks"][0]
        self.assertEqual((nt["date"], nt["status"], nt["items"][0]["done_reps"]), ("2026-12-01", "planned", None))
        r = self.c.post("/api/kine/week/copy", data=body, content_type="application/json")
        self.assertEqual(r.json(), {"created": 0, "skipped": 1})

    def test_delete_task(self):
        self.post(protocol_id=str(self.proto.id))
        tid = self.week()["tasks"][0]["id"]
        self.assertEqual(self.c.delete(f"/api/kine/tasks/{tid}").status_code, 200)
        self.assertEqual(self.week()["tasks"], [])


class ExecutionTests(WeekBase):
    """1.5 — registrar lo realizado: todo completo, parcial por series, no realizada, deshacer."""

    def setUp(self):
        super().setUp()
        self.post(player_ids=[str(self.p1.id)], dates=["2026-11-24"], protocol_id=str(self.proto.id))
        self.task = self.week()["tasks"][0]

    def rec(self, client=None, **body):
        return (client or self.c).post(f"/api/kine/tasks/{self.task['id']}/record", data=json.dumps(body),
                                       content_type="application/json")

    def test_complete_marks_everything_as_prescribed(self):
        t = self.rec(action="complete").json()
        self.assertEqual(t["status"], "done")
        self.assertEqual(t["progress"], 1.0)
        self.assertEqual([i["done_reps"] for i in t["items"]], [[6, 6, 6], [8, 8, 8]])

    def test_partial_reps_give_partial_status_and_progress(self):
        nord, cope = self.task["items"]
        t = self.rec(items=[{"id": nord["id"], "done_reps": [6, 6, 4]},
                            {"id": cope["id"], "done_reps": [8, 8, 8]}]).json()
        self.assertEqual(t["status"], "partial")
        # Nórdico 16/18 = 0,889 · Copenhague 1 → promedio 0,944
        self.assertAlmostEqual(t["progress"], 0.944, places=3)

    def test_unrecorded_item_keeps_task_partial_not_zero(self):
        nord = self.task["items"][0]
        t = self.rec(items=[{"id": nord["id"], "done_reps": [6, 6, 6]}]).json()
        self.assertEqual((t["status"], t["progress"]), ("partial", 1.0))

    def test_not_done_requires_reason(self):
        self.assertEqual(self.rec(action="not_done").status_code, 400)
        t = self.rec(action="not_done", reason="No se presentó").json()
        self.assertEqual((t["status"], t["reason"], t["progress"]), ("not_done", "No se presentó", 0.0))

    def test_reset_back_to_planned(self):
        self.rec(action="complete")
        t = self.rec(action="reset").json()
        self.assertEqual((t["status"], t["progress"], t["items"][0]["done_reps"]), ("planned", None, None))

    def test_only_the_area_can_record(self):
        self.assertEqual(self.rec(client=self.client_for(self.maso), action="complete").status_code, 403)

    def test_day_lists_only_my_areas(self):
        r = self.c.get(f"/api/kine/day?category_id={self.cat.id}&date=2026-11-24").json()
        self.assertEqual([t["player_name"] for t in r["tasks"]], ["Ana Uno"])
        self.assertIn("No se presentó", r["reasons"])
        r = self.client_for(self.maso).get(f"/api/kine/day?category_id={self.cat.id}&date=2026-11-24").json()
        self.assertEqual(r["tasks"], [])

    def test_editing_plan_keeps_recorded_items(self):
        nord, cope = self.task["items"]
        self.rec(items=[{"id": nord["id"], "done_reps": [6, 6, 4]}])
        r = self.c.patch(f"/api/kine/tasks/{self.task['id']}", data=json.dumps({"items": [
            {"activity_id": str(self.nordico.id), "sets": 3, "reps": "6"}]}), content_type="application/json")
        self.assertEqual(r.json()["items"][0]["done_reps"], [6, 6, 4])


class PlayerFlagsTests(WeekBase):
    def test_week_and_day_flag_players_with_alerts_or_injury(self):
        from goals.models import Alert
        Alert.objects.create(player=self.p1, source_type="threshold", severity="warning", message="CK alta")
        Alert.objects.create(player=self.p1, source_type="molestia", severity="critical", message="Molestia isquio")
        self.p2.status = "injured"
        self.p2.save(update_fields=["status"])
        from datetime import datetime
        from django.utils import timezone as tz
        from exams.models import Episode, ExamResult, ExamTemplate
        lt = ExamTemplate.objects.create(name="Lesiones", slug="lesiones", department=self.maso_dept, is_episodic=True,
                                         config_schema={"fields": [{"key": "stage", "type": "categorical",
                                                                    "options": ["aguda", "rtt"]}]},
                                         episode_config={"stage_field": "stage", "closed_stage": "closed"})
        ep = Episode.objects.create(player=self.p2, template=lt, stage="aguda", title="Desgarro — Isquiotibial",
                                    started_at=tz.make_aware(datetime(2026, 11, 20, 12)))
        ExamResult.objects.create(player=self.p2, template=lt, episode=ep, recorded_at=ep.started_at,
                                  result_data={"stage": "aguda", "expected_return_date": "2026-12-10"})
        # Crear la lesión recalcula el estado del jugador; se fija después.
        from core.models import Player
        Player.objects.filter(pk=self.p2.pk).update(status="injured")
        flags = self.week()["flags"]
        self.assertEqual((flags[str(self.p1.id)]["alerts"], flags[str(self.p1.id)]["severity"]), (2, "critical"))
        inj = flags[str(self.p2.id)]["injuries"][0]
        self.assertEqual((inj["title"], inj["since"], inj["expected_return"]),
                         ("Desgarro — Isquiotibial", "2026-11-20", "2026-12-10"))
        self.assertEqual(flags[str(self.p2.id)]["status_label"], "Lesionado")
        self.post(player_ids=[str(self.p1.id)], protocol_id=str(self.proto.id))
        day = self.c.get(f"/api/kine/day?category_id={self.cat.id}&date=2026-11-24").json()
        self.assertIn("Molestia isquio", day["flags"][str(self.p1.id)]["messages"])


class DailyPlanTests(WeekBase):
    def test_daily_shows_yesterday_and_today(self):
        self.post(player_ids=[str(self.p1.id)], dates=["2026-11-24", "2026-11-25"], protocol_id=str(self.proto.id))
        r = self.c.get(f"/api/kine/daily?category_id={self.cat.id}&date=2026-11-25").json()
        self.assertEqual((r["yesterday"]["date"], len(r["yesterday"]["tasks"])), ("2026-11-24", 1))
        self.assertEqual((r["today"]["date"], len(r["today"]["tasks"])), ("2026-11-25", 1))
        self.assertEqual(r["today"]["tasks"][0]["player_name"], "Ana Uno")
        self.assertEqual(len(r["players"]), 2)

    def test_last_daily_recap_counts_kine_tasks(self):
        from datetime import date
        from api.daily_report import _last_daily
        self.post(player_ids=[str(self.p1.id), str(self.p2.id)], dates=["2026-11-24"], protocol_id=str(self.proto.id))
        rec = _last_daily(self.cat, [self.p1.id, self.p2.id], date(2026, 11, 25))
        self.assertEqual((rec["date"], rec["kine"]), ("2026-11-24", 2))


class PlayerPlanTests(WeekBase):
    def test_player_plan_this_week_and_compliance(self):
        from datetime import date
        from unittest import mock
        self.post(player_ids=[str(self.p1.id)], dates=["2026-11-24", "2026-11-25"], protocol_id=str(self.proto.id))
        tid = self.week()["tasks"][0]["id"]
        self.c.post(f"/api/kine/tasks/{tid}/record", data=json.dumps({"action": "complete"}),
                    content_type="application/json")
        with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 11, 26)):
            r = self.c.get(f"/api/kine/player/{self.p1.id}?weeks=2").json()
        self.assertEqual(len(r["this_week"]["tasks"]), 2)
        gym = r["weeks"][0]["areas"][0]
        self.assertEqual((r["weeks"][0]["start"], gym["total"], gym["done"], gym["planned"], gym["compliance"]),
                         ("2026-11-23", 2, 1, 1, 1.0))


class ComplianceTests(WeekBase):
    def test_compliance_by_area_player_reasons_and_pending(self):
        from datetime import date
        from unittest import mock
        self.post(player_ids=[str(self.p1.id), str(self.p2.id)], dates=["2026-11-24"], protocol_id=str(self.proto.id))
        self.post(player_ids=[str(self.p1.id)], dates=["2026-11-25"], protocol_id=str(self.proto.id))
        tasks = sorted(self.week()["tasks"], key=lambda t: (t["date"], t["player_id"] != str(self.p1.id)))
        rec = lambda tid, **b: self.c.post(f"/api/kine/tasks/{tid}/record", data=json.dumps(b),
                                          content_type="application/json")
        rec(tasks[0]["id"], action="complete")                              # p1 24 → 100 %
        rec(tasks[1]["id"], action="not_done", reason="No se presentó")     # p2 24 → 0 %
        # p1 25 → sin registro (vencida)
        with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 11, 26)):
            r = self.c.get(f"/api/kine/compliance?category_id={self.cat.id}&desde=2026-11-23&hasta=2026-11-29").json()
        t = r["total"]
        self.assertEqual((t["total"], t["due"], t["recorded"], t["pending"]), (3, 3, 2, 1))
        self.assertEqual((t["compliance"], t["record_rate"]), (0.5, 0.667))
        self.assertEqual(r["areas"][0]["area"]["name"], "Gimnasio")
        self.assertEqual(r["reasons"], [{"reason": "No se presentó", "count": 1}])
        self.assertEqual(r["players"][0]["name"], "Beto Dos")  # peor cumplimiento primero
        self.assertEqual(r["players"][0]["tasks"][0]["reason"], "No se presentó")  # el detalle viaja
        self.assertEqual({a["name"] for a in r["activities"]}, {"Nórdico", "Copenhague"})
        self.assertEqual(r["responsables"][0]["total"], 3)
