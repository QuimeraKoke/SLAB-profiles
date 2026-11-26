"""team_boxplot: caja por jugador con su historia del período + último valor."""
from __future__ import annotations

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from core.models import Category, Club, Department, Player
from dashboards.models import (
    ChartType, TeamReportLayout, TeamReportSection, TeamReportWidget, TeamReportWidgetDataSource,
)
from dashboards.team_aggregation import resolve_team_widget
from dashboards.team_boxplot import box_stats, quantile
from exams.models import ExamResult, ExamTemplate


class BoxStatsTests(TestCase):
    def test_quartiles_like_numpy(self):
        s = [1, 2, 3, 4, 5, 6, 7, 8]
        self.assertAlmostEqual(quantile(s, 0.25), 2.75)
        self.assertAlmostEqual(quantile(s, 0.5), 4.5)
        self.assertAlmostEqual(quantile(s, 0.75), 6.25)

    def test_tukey_whiskers_and_outliers(self):
        b = box_stats([100, 110, 120, 130, 140, 900])
        self.assertEqual(b["outliers"], [900])
        self.assertEqual(b["whisker_high"], 140)
        self.assertEqual(b["whisker_low"], 100)

    def test_single_value(self):
        b = box_stats([300])
        self.assertEqual((b["q1"], b["median"], b["q3"], b["outliers"]), (300, 300, 300, []))


class TeamBoxplotResolverTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        club = Club.objects.create(name="FC")
        dept = Department.objects.create(club=club, name="Médico", slug="medico")
        cls.cat = Category.objects.create(club=club, name="Primer Equipo")
        cls.t = ExamTemplate.objects.create(
            name="CK", slug="ck", department=dept,
            config_schema={"fields": [{"key": "ck", "label": "CK", "type": "number", "unit": "U/L"}]})
        cls.t.applicable_categories.add(cls.cat)
        layout = TeamReportLayout.objects.create(department=dept, category=cls.cat, name="Médico")
        sec = TeamReportSection.objects.create(layout=layout, title="CK")
        cls.w = TeamReportWidget.objects.create(section=sec, chart_type=ChartType.TEAM_BOXPLOT.value, title="CK")
        TeamReportWidgetDataSource.objects.create(widget=cls.w, template=cls.t, field_keys=["ck"])
        cls.a = Player.objects.create(category=cls.cat, first_name="Ana", last_name="A")
        cls.b = Player.objects.create(category=cls.cat, first_name="Beto", last_name="B")
        Player.objects.create(category=cls.cat, first_name="Sin", last_name="Datos")
        now = timezone.now()
        for i, v in enumerate([200, 220, 240, 260, 900]):   # último = 900
            ExamResult.objects.create(player=cls.a, template=cls.t, recorded_at=now - timedelta(days=10 - i),
                                      result_data={"ck": v})
        ExamResult.objects.create(player=cls.b, template=cls.t, recorded_at=now - timedelta(days=100),
                                  result_data={"ck": 5000})   # fuera de 30 días
        ExamResult.objects.create(player=cls.b, template=cls.t, recorded_at=now - timedelta(days=2),
                                  result_data={"ck": 400})

    def resolve(self, days=30, **cfg):
        self.w.display_config = cfg
        self.w.save()
        return resolve_team_widget(self.w, self.cat, date_from=timezone.now() - timedelta(days=days),
                                   date_to=timezone.now())

    def test_payload_per_player_with_last_value(self):
        out = self.resolve()
        self.assertEqual(out["chart_type"], "team_boxplot")
        self.assertEqual(out["field"]["unit"], "U/L")
        a = next(p for p in out["players"] if p["name"] == "Ana A")
        self.assertEqual(a["n"], 5)
        self.assertEqual(a["last"]["value"], 900)
        self.assertEqual(a["median"], 240)
        self.assertEqual(out["without_data"], 1)

    def test_period_bounds_the_history(self):
        b = next(p for p in self.resolve(days=30)["players"] if p["name"] == "Beto B")
        self.assertEqual(b["n"], 1)
        b = next(p for p in self.resolve(days=365)["players"] if p["name"] == "Beto B")
        self.assertEqual((b["n"], b["max"]), (2, 5000))

    def test_sort_by_last_value(self):
        out = self.resolve(sort="last_desc")
        self.assertEqual([p["name"] for p in out["players"]], ["Ana A", "Beto B"])
