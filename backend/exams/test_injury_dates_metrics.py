"""Lote A (visita U. de Chile): fechas de la lesión editables y cifras calculadas.

  - El inicio es el día de la lesión, no el día en que se cargó.
  - Inicio y alta se corrigen a mano, con reglas que evitan reabrir la lesión.
  - Días perdidos, partidos perdidos y severidad Fuller salen de las fechas.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.utils import timezone
from ninja.errors import HttpError

from api.schemas import EpisodePatchIn, StageAdvanceIn
from core.models import Category, Club, Department, Player
from events.models import Event
from exams.episode_lifecycle import injury_start
from exams.injury_metrics import fuller, metrics
from exams.injury_ranges import injury_ranges
from exams.models import Episode, ExamResult, ExamTemplate


class InjuryDatesMetricsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = Club.objects.create(name="FC")
        cls.dept = Department.objects.create(club=cls.club, name="Médico", slug="medico")
        call_command("seed_lesiones", "--club", "FC", "--create-if-missing", stdout=StringIO())
        cls.t = ExamTemplate.objects.get(slug="lesiones")
        cls.cat = Category.objects.create(club=cls.club, name="Primer Equipo")
        cls.p = Player.objects.create(category=cls.cat, first_name="Andrés", last_name="Bolaño")
        cls.su = get_user_model().objects.create_superuser("su", "su@x.com", "x")

    def setUp(self):
        self.hoy = timezone.localdate()

    # ── helpers ─────────────────────────────────────────────────────────
    def at(self, d, h=12):
        return timezone.make_aware(datetime.combine(d, datetime.min.time().replace(hour=h)))

    def episodio(self, inicio_dias=20, stages=(("aguda", 20),)):
        ep = Episode.objects.create(player=self.p, template=self.t,
                                    started_at=self.at(self.hoy - timedelta(days=inicio_dias)))
        for st, hace in stages:
            ExamResult.objects.create(player=self.p, template=self.t, episode=ep,
                                      recorded_at=self.at(self.hoy - timedelta(days=hace)),
                                      result_data={"stage": st, "body_part": "Muslo"})
        from exams.episode_lifecycle import refresh_episode_from_results
        refresh_episode_from_results(ep)
        ep.refresh_from_db()
        return ep

    def req(self):
        r = RequestFactory().patch("/x")
        r.user = self.su
        return r

    def patch(self, ep, **kw):
        from api.routers import update_episode
        return update_episode(self.req(), str(ep.pk), EpisodePatchIn(**kw))

    def partido(self, hace):
        Event.objects.create(club=self.club, department=self.dept, event_type=Event.TYPE_MATCH,
                             title="Partido", starts_at=self.at(self.hoy - timedelta(days=hace), 18),
                             scope=Event.SCOPE_CATEGORY, category=self.cat)

    # ── inicio = día de la lesión ───────────────────────────────────────
    def test_injury_start_uses_the_injury_date(self):
        cargada = self.at(self.hoy, 10)
        sab = self.hoy - timedelta(days=2)
        self.assertEqual(timezone.localtime(injury_start({"diagnosed_at": sab.isoformat()}, cargada)).date(), sab)
        # Sin fecha, futura o el mismo día: queda el registro.
        self.assertEqual(injury_start({}, cargada), cargada)
        self.assertEqual(injury_start({"diagnosed_at": (self.hoy + timedelta(days=1)).isoformat()}, cargada), cargada)
        self.assertEqual(injury_start({"diagnosed_at": self.hoy.isoformat()}, cargada), cargada)

    def test_repair_command_moves_only_earlier_starts(self):
        ep = Episode.objects.create(player=self.p, template=self.t, started_at=self.at(self.hoy - timedelta(days=3)))
        ExamResult.objects.create(player=self.p, template=self.t, episode=ep, recorded_at=ep.started_at,
                                  result_data={"stage": "aguda",
                                               "diagnosed_at": (self.hoy - timedelta(days=9)).isoformat()})
        call_command("reparar_inicio_lesiones", "--commit", stdout=StringIO())
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.started_at).date(), self.hoy - timedelta(days=9))
        out = StringIO()
        call_command("reparar_inicio_lesiones", stdout=out)
        self.assertIn("0 lesiones", out.getvalue())

    # ── corregir fechas ─────────────────────────────────────────────────
    def test_edit_start(self):
        ep = self.episodio()
        self.patch(ep, started_at=(self.hoy - timedelta(days=25)).isoformat())
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.started_at).date(), self.hoy - timedelta(days=25))

    def test_start_cannot_be_future_or_after_discharge(self):
        ep = self.episodio(stages=(("aguda", 20), ("closed", 5)))
        with self.assertRaises(HttpError):
            self.patch(ep, started_at=(self.hoy + timedelta(days=1)).isoformat())
        with self.assertRaises(HttpError) as ctx:
            self.patch(ep, started_at=(self.hoy - timedelta(days=2)).isoformat())
        self.assertIn("posterior al alta", str(ctx.exception))

    def test_edit_discharge_moves_the_closing_record_and_survives_refresh(self):
        ep = self.episodio(stages=(("aguda", 20), ("rtp", 10), ("closed", 2)))
        self.patch(ep, ended_at=(self.hoy - timedelta(days=6)).isoformat())
        ep.refresh_from_db()
        self.assertEqual(ep.status, Episode.STATUS_CLOSED)
        self.assertEqual(timezone.localtime(ep.ended_at).date(), self.hoy - timedelta(days=6))
        # Un refresh posterior (cualquier edición de registro) no la pisa.
        from exams.episode_lifecycle import refresh_episode_from_results
        refresh_episode_from_results(ep)
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.ended_at).date(), self.hoy - timedelta(days=6))

    def test_discharge_cannot_precede_last_update_nor_apply_to_open_injury(self):
        ep = self.episodio(stages=(("aguda", 20), ("rtp", 10), ("closed", 2)))
        with self.assertRaises(HttpError) as ctx:
            self.patch(ep, ended_at=(self.hoy - timedelta(days=12)).isoformat())
        self.assertIn("anterior a la última actualización", str(ctx.exception))
        abierta = self.episodio(stages=(("aguda", 20),))
        with self.assertRaises(HttpError) as ctx:
            self.patch(abierta, ended_at=self.hoy.isoformat())
        self.assertIn("sigue abierta", str(ctx.exception))

    def test_discharge_carries_availability_set_by_dar_de_alta(self):
        from api.routers import advance_episode_stage
        ep = self.episodio(stages=(("aguda", 20),))
        r = RequestFactory().post("/x")
        r.user = self.su
        advance_episode_stage(r, str(ep.pk), StageAdvanceIn(stage="closed", effective_date=self.hoy.isoformat()))
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.available_at).date(), self.hoy)
        self.patch(ep, ended_at=(self.hoy - timedelta(days=3)).isoformat())
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.available_at).date(), self.hoy - timedelta(days=3))

    def test_force_closed_episode_discharge_is_written_directly(self):
        ep = self.episodio(stages=(("aguda", 20),))
        self.patch(ep, status="closed")
        self.patch(ep, ended_at=(self.hoy - timedelta(days=4)).isoformat())
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.ended_at).date(), self.hoy - timedelta(days=4))

    # ── cifras ──────────────────────────────────────────────────────────
    def test_fuller_bands(self):
        self.assertEqual([fuller(d) for d in (0, 1, 3, 4, 7, 8, 28, 29)],
                         ["Sin tiempo perdido", "Minima", "Minima", "Leve", "Leve", "Moderada", "Moderada", "Severa"])

    def test_metrics_closed_injury(self):
        ep = self.episodio(stages=(("aguda", 20), ("rtt", 12), ("rtp", 8), ("closed", 5)))
        ep.available_at = self.at(self.hoy - timedelta(days=8))
        ep.save()
        for hace in (19, 15, 8, 3):  # 19 y 15 dentro; 8 = día del RTP (ya disponible); 3 después
            self.partido(hace)
        m = metrics(ep)
        self.assertEqual((m["dias_rtt"], m["dias_rtp"], m["dias_alta"]), (8, 12, 15))
        self.assertEqual(m["dias_perdidos"], 12)       # hasta RTP, no hasta el alta
        self.assertEqual(m["partidos_perdidos"], 2)
        self.assertEqual(m["severidad"], "Moderada")
        self.assertFalse(m["en_curso"])

    def test_metrics_open_injury_is_provisional_and_counts_to_today(self):
        ep = self.episodio(inicio_dias=5, stages=(("aguda", 5),))
        self.partido(2)
        self.partido(-3)  # futuro: no se perdió todavía
        m = metrics(ep)
        self.assertEqual((m["dias_perdidos"], m["partidos_perdidos"], m["severidad"], m["en_curso"]),
                         (5, 1, "Leve", True))

    def test_rtt_falls_back_to_a_later_clinical_stage_but_not_to_discharge(self):
        ep = self.episodio(stages=(("aguda", 20), ("rtp", 6)))
        m = metrics(ep)
        self.assertEqual(m["dias_rtt"], 14)  # sin etapa RTT: la primera etapa posterior
        self.assertEqual(m["dias_rtp"], 14)
        directo = self.episodio(stages=(("aguda", 20), ("closed", 4)))
        self.assertIsNone(metrics(directo)["rtt"])  # aguda → alta: no hubo RTT registrado

    def test_legacy_stage_names_count(self):
        ep = self.episodio(stages=(("injured", 20), ("reintegration", 9), ("closed", 2)))
        self.assertEqual(metrics(ep)["dias_rtt"], 11)

    def test_injury_ranges_use_computed_values_not_typed_ones(self):
        ep = self.episodio(stages=(("aguda", 20), ("closed", 10)))
        cierre = ExamResult.objects.filter(episode=ep).order_by("-recorded_at").first()
        cierre.result_data = {"stage": "closed", "severity": "Minima", "dias_perdidos": 2}  # tipeado a mano
        cierre.save()
        ep.refresh_from_db()
        row = injury_ranges([Episode.objects.select_related("template", "player").get(pk=ep.pk)])[0]
        self.assertEqual(row["summary"]["dias_perdidos"], 10)
        self.assertEqual(row["summary"]["severity"], "Moderada")

    def test_episode_payload_carries_metrics(self):
        ep = self.episodio()
        out = self.patch(ep, started_at=(self.hoy - timedelta(days=21)).isoformat())
        self.assertEqual(out["metrics"]["dias_perdidos"], 21)
        self.assertTrue(out["metrics"]["en_curso"])

    # ── ajustes tras la revisión ─────────────────────────────────────────

    def test_editar_datos_with_new_injury_date_moves_the_start(self):
        from api.routers import create_result
        from api.schemas import ResultIn
        ep = self.episodio()
        nueva = (self.hoy - timedelta(days=24)).isoformat()
        r = RequestFactory().post("/x")
        r.user = self.su
        create_result(r, ResultIn(player_id=self.p.id, template_id=self.t.id, episode_id=ep.id,
                                  recorded_at=timezone.now(), raw_data={"stage": "aguda", "diagnosed_at": nueva}))
        ep.refresh_from_db()
        self.assertEqual(timezone.localtime(ep.started_at).date().isoformat(), nueva)

    def test_editar_datos_with_same_date_changes_nothing(self):
        from exams.episode_dates import sync_start_from_data
        ep = self.episodio()
        same = timezone.localtime(ep.started_at).date().isoformat()
        self.assertFalse(sync_start_from_data(ep, {"diagnosed_at": same}))
        self.assertFalse(sync_start_from_data(ep, {}))

    def test_computed_fields_are_hidden_and_not_required(self):
        t = self.t
        fields = [dict(f) for f in t.config_schema["fields"]]
        for f in fields:  # simula una plantilla anterior al cambio
            if f["key"] in ("severity", "dias_perdidos", "partidos_perdidos"):
                f.pop("form_hidden", None)
                if f["key"] == "severity":
                    f["required"] = True
        t.config_schema = {**t.config_schema, "fields": fields}
        t.save()
        call_command("lesiones_campos_calculados", "--commit", stdout=StringIO())
        t.refresh_from_db()
        got = {f["key"]: f for f in t.config_schema["fields"]}
        for k in ("severity", "dias_perdidos", "partidos_perdidos"):
            self.assertTrue(got[k]["form_hidden"])
            self.assertFalse(got[k].get("required"))
        self.assertIn("body_part", got)  # el resto intacto

    def test_signed_url_can_force_download_with_the_filename(self):
        from urllib.parse import unquote

        from api.routers import _public_signed_get_url
        url = _public_signed_get_url("x/informe.pdf", download_as="Resonancia rodilla ñ.pdf")
        self.assertIn("response-content-disposition=attachment", unquote(url))
        self.assertIn("Resonancia", unquote(url))
        self.assertNotIn("response-content-disposition", _public_signed_get_url("x/informe.pdf"))


class StaleInjuryTests(TestCase):
    """Lesión abierta sin actualizar > INJURY_STALE_DAYS → "¿sigue lesionado?"."""

    @classmethod
    def setUpTestData(cls):
        club = Club.objects.create(name="FC")
        Department.objects.create(club=club, name="Médico", slug="medico")
        call_command("seed_lesiones", "--club", "FC", "--create-if-missing", stdout=StringIO())
        cls.t = ExamTemplate.objects.get(slug="lesiones")
        cls.cat = Category.objects.create(club=club, name="Serie 2009")
        cls.p = Player.objects.create(category=cls.cat, first_name="Andher", last_name="G")

    def ep(self, days_ago_start, days_ago_last):
        hoy = timezone.localdate()
        at = lambda n: timezone.make_aware(datetime.combine(hoy - timedelta(days=n), datetime.min.time().replace(hour=12)))
        e = Episode.objects.create(player=self.p, template=self.t, started_at=at(days_ago_start))
        ExamResult.objects.create(player=self.p, template=self.t, episode=e, recorded_at=at(days_ago_last),
                                  result_data={"stage": "aguda"})
        return e

    def test_staleness_uses_last_record_or_note(self):
        from exams.injury_metrics import last_updates, staleness
        from exams.models import EpisodeNote
        e = self.ep(400, 400)
        lu = last_updates([e.id])[e.id]
        self.assertEqual(staleness(lu), 400)
        # Una entrada de bitácora reciente la deja al día.
        EpisodeNote.objects.create(episode=e, entry_date=timezone.localdate() - timedelta(days=3), note="control")
        self.assertIsNone(staleness(last_updates([e.id])[e.id]))

    def test_daily_flags_stale_open_injury(self):
        from api.daily_report import _lesionado, _open_episodes
        self.ep(200, 200)
        self.p.status = "injured"
        self.p.save(update_fields=["status"])
        eps = _open_episodes({self.p.id})
        row = _lesionado(self.p, eps.get(self.p.id), None, None, [], [], None, timezone.localdate())
        self.assertEqual(row["episode"]["stale_days"], 200)

    def test_fresh_injury_is_not_flagged(self):
        from api.daily_report import _open_episodes
        self.ep(10, 2)
        self.assertIsNone(_open_episodes({self.p.id})[self.p.id]["stale_days"])
