"""Medicación por tablero: lo vigente de cada jugador, editable en bloque.

Lo que protegen, por orden de qué dolería más:

  1. WADA al día en las TRES operaciones. El signal sólo mira creaciones; si
     editar el medicamento no moviera la alerta, el tablero dejaría un
     prohibido sin aviso (o un aviso sobre algo que ya es paracetamol).
  2. Todo o nada: un guardado con un error no deja la mitad aplicada.
  3. Qué se ve como vigente, y que nadie toque registros de otra categoría.
"""
from __future__ import annotations

import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from api.auth import issue_token
from core.models import Category, Club, Department, Player, StaffMembership
from exams.models import ExamResult, ExamTemplate
from goals.models import Alert, AlertSource, AlertStatus

User = get_user_model()


class MedicacionBoardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = Club.objects.create(name="Universidad de Chile")
        cls.dept = Department.objects.create(club=cls.club, name="Médico", slug="medico")
        cls.cat = Category.objects.create(club=cls.club, name="Primer Equipo", is_senior=True)
        cls.other = Category.objects.create(club=cls.club, name="Sub 21")
        for c in (cls.cat, cls.other):
            c.departments.add(cls.dept)
        call_command("seed_medicacion_template", "--create-if-missing",
                     "--club", "Universidad de Chile", verbosity=0)
        cls.template = ExamTemplate.objects.get(slug="medicacion", department=cls.dept, is_active_version=True)
        cls.template.applicable_categories.add(cls.cat, cls.other)
        cls.players = [Player.objects.create(category=cls.cat, first_name=f"J{i}", last_name=f"Ap{i}")
                       for i in range(3)]
        cls.outsider = Player.objects.create(category=cls.other, first_name="Otro", last_name="Sub21")

    def setUp(self):
        self.user = User.objects.create_superuser(username="root", password="x")
        m = StaffMembership.objects.create(user=self.user, club=self.club, all_departments=True)
        m.categories.add(self.cat, self.other)
        self.client = Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(self.user)[0]}")
        self.today = timezone.localdate()

    # ── helpers ─────────────────────────────────────────────────────────
    def _drug(self, level: str) -> str:
        field = next(f for f in self.template.config_schema["fields"] if f["key"] == "medicamento")
        return next(o for o, r in field["option_risk"].items() if (r or "").upper() == level)

    def _data(self, drug=None, **extra):
        return {"medicamento": drug or self._drug("PERMITIDO"), "fecha_inicio": self.today.isoformat(), **extra}

    def _record(self, player, **data):
        return ExamResult.objects.create(player=player, template=self.template,
                                         recorded_at=timezone.now(), result_data=self._data(**data))

    def _get(self, category=None):
        return self.client.get("/api/board", {"template_id": str(self.template.id),
                                              "category_id": str((category or self.cat).id)})

    def _save(self, create=(), update=(), delete=(), category=None):
        return self.client.post("/api/board", data=json.dumps({
            "template_id": str(self.template.id), "category_id": str((category or self.cat).id),
            "create": list(create), "update": list(update), "delete": [str(x) for x in delete],
        }), content_type="application/json")

    def _alerts(self, result):
        return Alert.objects.filter(source_type=AlertSource.MEDICATION, source_id=result.id,
                                    status=AlertStatus.ACTIVE)

    # ── configuración ───────────────────────────────────────────────────
    def test_board_is_the_default_and_single_stays(self):
        cfg = self.template.input_config
        self.assertEqual(cfg["default_input_mode"], "board")
        self.assertIn("single", cfg["input_modes"])
        # La grilla con receta común se probó en agosto y no servía.
        self.assertNotIn("team_table", cfg["input_modes"])

    def test_quantity_and_presentation_follow_the_dose(self):
        keys = [f["key"] for f in self.template.config_schema["fields"]]
        self.assertEqual(keys[keys.index("dosis"):keys.index("dosis") + 3], ["dosis", "cantidad", "presentacion"])

    def test_upgrade_command_adds_fields_in_place_without_touching_the_drug_list(self):
        t = self.template
        fields = [f for f in t.config_schema["fields"] if f["key"] not in ("cantidad", "presentacion")]
        med = next(f for f in fields if f["key"] == "medicamento")
        med["options"].append("Remedio del club")  # editado por el club: no se pierde
        t.config_schema = {**t.config_schema, "fields": fields}
        t.input_config = {"input_modes": ["single"], "default_input_mode": "single"}
        t.save()
        call_command("medicacion_tablero", "--commit", verbosity=0)
        t.refresh_from_db()
        keys = [f["key"] for f in t.config_schema["fields"]]
        self.assertIn("cantidad", keys)
        self.assertIn("presentacion", keys)
        self.assertIn("Remedio del club", next(f for f in t.config_schema["fields"] if f["key"] == "medicamento")["options"])
        self.assertEqual(t.input_config["default_input_mode"], "board")
        # Idempotente.
        call_command("medicacion_tablero", "--commit", verbosity=0)
        t.refresh_from_db()
        self.assertEqual([f["key"] for f in t.config_schema["fields"]].count("cantidad"), 1)

    # ── lectura ─────────────────────────────────────────────────────────
    def test_board_lists_only_current_records(self):
        p = self.players[0]
        ongoing = self._record(p, fecha_fin=(self.today + timedelta(days=3)).isoformat())
        ends_today = self._record(p, fecha_fin=self.today.isoformat())
        self._record(p, fecha_fin=(self.today - timedelta(days=1)).isoformat())  # terminó ayer
        open_recent = self._record(p, fecha_inicio=(self.today - timedelta(days=5)).isoformat())
        self._record(p, fecha_inicio=(self.today - timedelta(days=40)).isoformat())  # sin fin, viejo
        r = self._get()
        self.assertEqual(r.status_code, 200, r.content[:300])
        ids = {x["id"] for x in r.json()["records"]}
        self.assertEqual(ids, {str(ongoing.id), str(ends_today.id), str(open_recent.id)})
        self.assertEqual(len(r.json()["players"]), 3)

    def test_board_does_not_leak_other_categories(self):
        self._record(self.outsider)
        ids = {x["player_id"] for x in self._get().json()["records"]}
        self.assertNotIn(str(self.outsider.id), ids)

    # ── guardado ────────────────────────────────────────────────────────
    def test_create_update_delete_in_one_save(self):
        p0, p1 = self.players[:2]
        keep = self._record(p0, dosis="1 g")
        gone = self._record(p1)
        r = self._save(
            create=[{"player_id": str(p1.id), "result_data": self._data(cantidad=14, presentacion="Comprimido")}],
            update=[{"id": str(keep.id), "result_data": self._data(dosis="500 mg c/8h", cantidad=10)}],
            delete=[gone.id],
        )
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json() | {"wada_alerts": 0}, {"created": 1, "updated": 1, "deleted": 1, "wada_alerts": 0})
        keep.refresh_from_db()
        self.assertEqual(keep.result_data["dosis"], "500 mg c/8h")
        self.assertEqual(keep.result_data["cantidad"], 10)
        self.assertFalse(ExamResult.objects.filter(id=gone.id).exists())
        new = ExamResult.objects.get(player=p1, template=self.template)
        self.assertEqual(new.result_data["presentacion"], "Comprimido")

    def test_all_or_nothing(self):
        keep = self._record(self.players[0], dosis="1 g")
        r = self._save(
            update=[{"id": str(keep.id), "result_data": self._data(dosis="cambiada")}],
            create=[{"player_id": str(self.players[1].id), "result_data": {"dosis": "sin medicamento"}}],
        )
        self.assertEqual(r.status_code, 400)
        keep.refresh_from_db()
        self.assertEqual(keep.result_data["dosis"], "1 g")
        self.assertEqual(ExamResult.objects.filter(template=self.template).count(), 1)

    def test_cannot_touch_records_of_another_category(self):
        foreign = self._record(self.outsider)
        self.assertEqual(self._save(delete=[foreign.id]).status_code, 400)
        self.assertEqual(self._save(create=[{"player_id": str(self.outsider.id),
                                             "result_data": self._data()}]).status_code, 400)
        self.assertTrue(ExamResult.objects.filter(id=foreign.id).exists())

    def test_permissions_follow_each_operation(self):
        rec = self._record(self.players[0])
        user = User.objects.create_user(username="editor", password="x")
        m = StaffMembership.objects.create(user=user, club=self.club, all_departments=True)
        m.categories.add(self.cat)
        user.user_permissions.add(*Permission.objects.filter(
            codename__in=["add_examresult", "change_examresult"], content_type__app_label="exams"))
        c = Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(user)[0]}")
        body = {"template_id": str(self.template.id), "category_id": str(self.cat.id)}
        r = c.post("/api/board", data=json.dumps({**body, "delete": [str(rec.id)]}), content_type="application/json")
        self.assertEqual(r.status_code, 403)
        r = c.post("/api/board", data=json.dumps({**body, "update": [
            {"id": str(rec.id), "result_data": self._data(dosis="x")}]}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content[:300])

    # ── WADA ────────────────────────────────────────────────────────────
    def test_wada_alert_on_create(self):
        r = self._save(create=[{"player_id": str(self.players[0].id), "result_data": self._data(self._drug("PROHIBIDO"))}])
        self.assertEqual(r.json()["wada_alerts"], 1)
        res = ExamResult.objects.get(player=self.players[0], template=self.template)
        self.assertEqual(self._alerts(res).get().severity, "critical")

    def test_editing_into_a_prohibited_drug_raises_the_alert(self):
        rec = self._record(self.players[0])
        self.assertFalse(self._alerts(rec).exists())
        self._save(update=[{"id": str(rec.id), "result_data": self._data(self._drug("PROHIBIDO"))}])
        self.assertTrue(self._alerts(rec).exists())

    def test_editing_away_from_a_prohibited_drug_resolves_the_alert(self):
        rec = self._record(self.players[0], drug=self._drug("PROHIBIDO"))
        self.assertTrue(self._alerts(rec).exists())  # el signal de creación
        self._save(update=[{"id": str(rec.id), "result_data": self._data()}])
        self.assertFalse(self._alerts(rec).exists())

    def test_deleting_resolves_the_alert(self):
        rec = self._record(self.players[0], drug=self._drug("PROHIBIDO"))
        rid = rec.id
        self._save(delete=[rid])
        self.assertFalse(Alert.objects.filter(source_id=rid, status=AlertStatus.ACTIVE).exists())
