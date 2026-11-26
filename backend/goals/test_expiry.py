"""Caducidad de alertas (Lote B, visita U. de Chile): "si hoy hay alerta,
mañana es el último día en que aparece", configurable por alerta."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.utils import timezone

from core.models import Category, Club, Department, Player
from exams.models import ExamTemplate
from goals.evaluator import _upsert_alert
from goals.expiry import expire_by_age
from goals.models import Alert, AlertRule, AlertSource, AlertStatus

SCL = ZoneInfo("America/Santiago")


class AlertExpiryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        club = Club.objects.create(name="FC")
        dept = Department.objects.create(club=club, name="Médico", slug="medico")
        cls.cat = Category.objects.create(club=club, name="Primer Equipo")
        cls.p = Player.objects.create(category=cls.cat, first_name="A", last_name="B")
        cls.t = ExamTemplate.objects.create(
            name="CK", slug="ck", department=dept,
            config_schema={"fields": [{"key": "ck", "label": "CK", "type": "number"}]})
        cls.rule = AlertRule.objects.create(template=cls.t, field_key="ck", kind="bound", config={"upper": 800})

    def alert(self, source=AlertSource.THRESHOLD, source_id=None, fired=None):
        a = Alert.objects.create(player=self.p, source_type=source, source_id=source_id or self.rule.id,
                                 message="x", severity="warning")
        fired = fired or timezone.now()
        Alert.objects.filter(pk=a.pk).update(fired_at=fired, last_fired_at=fired)
        a.refresh_from_db()
        return a

    def at(self, d, h=10):
        return datetime(d.year, d.month, d.day, h, tzinfo=SCL)

    def status(self, a):
        a.refresh_from_db()
        return a.status

    def test_two_days_by_default_today_and_tomorrow(self):
        d = timezone.now().astimezone(SCL).date()
        a = self.alert(fired=self.at(d))
        expire_by_age(today=d + timedelta(days=1))
        self.assertEqual(self.status(a), AlertStatus.ACTIVE)   # mañana sigue
        expire_by_age(today=d + timedelta(days=2))
        self.assertEqual(self.status(a), AlertStatus.RESOLVED)  # pasado mañana no

    def test_day_is_counted_in_club_time_not_utc(self):
        d = timezone.now().astimezone(SCL).date()
        # 22:30 en Santiago ya es el día siguiente en UTC.
        a = self.alert(fired=self.at(d, 22) + timedelta(minutes=30))
        expire_by_age(today=d + timedelta(days=1))
        self.assertEqual(self.status(a), AlertStatus.ACTIVE)
        expire_by_age(today=d + timedelta(days=2))
        self.assertEqual(self.status(a), AlertStatus.RESOLVED)

    def test_per_rule_days_and_zero_never_expires(self):
        d = timezone.now().astimezone(SCL).date()
        self.rule.expires_after_days = 5
        self.rule.save()
        a = self.alert(fired=self.at(d))
        expire_by_age(today=d + timedelta(days=4))
        self.assertEqual(self.status(a), AlertStatus.ACTIVE)
        expire_by_age(today=d + timedelta(days=5))
        self.assertEqual(self.status(a), AlertStatus.RESOLVED)
        self.rule.expires_after_days = 0
        self.rule.save()
        b = self.alert(fired=self.at(d - timedelta(days=60)))
        expire_by_age(today=d)
        self.assertEqual(self.status(b), AlertStatus.ACTIVE)

    def test_refire_restarts_the_clock_and_after_expiry_a_new_alert_is_created(self):
        d = timezone.now().astimezone(SCL).date()
        a = self.alert(fired=self.at(d - timedelta(days=3)))
        expire_by_age(today=d)
        self.assertEqual(self.status(a), AlertStatus.RESOLVED)
        nueva = _upsert_alert(player=self.p, source_type=AlertSource.THRESHOLD, source_id=self.rule.id,
                              severity="warning", message="CK alta otra vez")
        self.assertNotEqual(nueva.pk, a.pk)
        self.assertEqual(nueva.status, AlertStatus.ACTIVE)

    def test_category_sources_use_category_config(self):
        d = timezone.now().astimezone(SCL).date()
        self.cat.load_config = {"alert_expiry": {"molestia": 3, "acwr": 0}}
        self.cat.save()
        mol = self.alert(AlertSource.MOLESTIA, fired=self.at(d - timedelta(days=2)))
        acwr = self.alert(AlertSource.ACWR, fired=self.at(d - timedelta(days=30)))
        load = self.alert(AlertSource.TRAINING_LOAD, fired=self.at(d - timedelta(days=2)))
        expire_by_age(today=d)
        self.assertEqual(self.status(mol), AlertStatus.ACTIVE)      # 3 días
        self.assertEqual(self.status(acwr), AlertStatus.ACTIVE)     # 0 = no caduca
        self.assertEqual(self.status(load), AlertStatus.RESOLVED)   # defecto 2

    def test_wada_goals_and_manual_are_untouched(self):
        d = timezone.now().astimezone(SCL).date()
        old = self.at(d - timedelta(days=10))
        keep = [self.alert(s, fired=old) for s in (AlertSource.MEDICATION, AlertSource.GOAL, AlertSource.MANUAL)]
        expire_by_age(today=d)
        self.assertEqual([self.status(a) for a in keep], [AlertStatus.ACTIVE] * 3)
