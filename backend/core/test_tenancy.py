"""One subdomain per club (core.tenancy) and what hangs off it: suggestions,
URLs in emails, the club-host check in JWTAuth and the session handoff."""
from __future__ import annotations

from unittest import mock

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import Client, TestCase, override_settings

from api.auth import issue_token
from api.routers import HANDOFF_SALT
from core import tenancy
from core.models import Club
from core.testing import club_admin

User = get_user_model()

PROD = dict(FRONTEND_BASE_URL="https://uchile.s-lab.cl", TENANT_BASE_DOMAIN="s-lab.cl")


class SubdomainRulesTests(TestCase):
    def test_suggestion_drops_generic_words(self):
        self.assertEqual(tenancy.suggest("Club Atlético Talleres"), "talleres")
        self.assertEqual(tenancy.suggest("CD Huachipato"), "huachipato")
        self.assertEqual(tenancy.suggest("Los Barrabases"), "los-barrabases")

    def test_suggestion_avoids_taken_and_reserved(self):
        Club.objects.create(name="Otro", subdomain="talleres")
        self.assertEqual(tenancy.suggest("Club Atlético Talleres"), "talleres-2")
        self.assertEqual(tenancy.suggest("Admin"), "admin-club")

    def test_normalize_rejects_bad_labels(self):
        for bad in ("", "-x", "x-", "con espacio", "ñandú", "admin", "www", "a" * 64):
            with self.assertRaises(tenancy.SubdomainError, msg=bad):
                tenancy.normalize(bad)
        self.assertEqual(tenancy.normalize("  Talleres "), "talleres")

    def test_validate_for_refuses_another_clubs_subdomain(self):
        Club.objects.create(name="A", subdomain="talleres")
        b = Club.objects.create(name="B", subdomain="b")
        with self.assertRaises(tenancy.SubdomainError):
            tenancy.validate_for(b, "talleres")
        self.assertEqual(tenancy.validate_for(b, "b"), "b")   # its own is fine


class UrlTests(TestCase):
    @override_settings(**PROD)
    def test_club_and_admin_urls(self):
        club = Club.objects.create(name="Talleres", subdomain="talleres")
        self.assertEqual(tenancy.club_url(club), "https://talleres.s-lab.cl")
        self.assertEqual(tenancy.admin_url(), "https://admin.s-lab.cl")

    @override_settings(**PROD)
    def test_club_without_subdomain_falls_back(self):
        self.assertEqual(tenancy.club_url(Club(name="x")), "https://uchile.s-lab.cl")

    @override_settings(FRONTEND_BASE_URL="http://localhost:3001", TENANT_BASE_DOMAIN="")
    def test_no_split_locally(self):
        club = Club.objects.create(name="Talleres", subdomain="talleres")
        self.assertEqual(tenancy.club_url(club), "http://localhost:3001")

    def test_base_domain_is_derived_from_the_frontend_url(self):
        from config.settings import _tenant_base

        self.assertEqual(_tenant_base("https://uchile.s-lab.cl"), "s-lab.cl")
        self.assertEqual(_tenant_base("http://x.localhost:3001"), "")
        self.assertEqual(_tenant_base("http://localhost:3000"), "")
        self.assertEqual(_tenant_base("http://a.b.example.com:8080"), "b.example.com:8080")

    @override_settings(**PROD)
    def test_welcome_email_links_to_the_clubs_host(self):
        from django.core import mail

        from core.tasks import send_welcome_email

        club = Club.objects.create(name="Club Atlético Talleres", subdomain="talleres")
        user = club_admin(club, "tomas")
        send_welcome_email(user.pk, "Temp-1234")
        body = mail.outbox[-1].body
        self.assertIn("https://talleres.s-lab.cl/login", body)
        self.assertIn("Bienvenido a SLAB — Club Atlético Talleres", mail.outbox[-1].subject)

    @override_settings(**PROD)
    def test_reset_link_uses_the_users_host(self):
        from core import account

        club = Club.objects.create(name="Talleres", subdomain="talleres")
        self.assertTrue(account.reset_url(club_admin(club, "u"))
                        .startswith("https://talleres.s-lab.cl/restablecer?"))
        su = User.objects.create_superuser(username="root", email="r@x.com", password="x")
        self.assertTrue(account.reset_url(su).startswith("https://admin.s-lab.cl/restablecer?"))


class ClubHostCheckTests(TestCase):
    def setUp(self):
        self.talleres = Club.objects.create(name="Talleres", subdomain="talleres")
        self.uchile = Club.objects.create(name="U", subdomain="uchile")
        self.user = club_admin(self.talleres, "tomas")

    def _get(self, path, host_club=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {issue_token(self.user)[0]}"}
        if host_club is not None:
            headers["HTTP_X_SLAB_CLUB"] = host_club
        return Client(**headers).get(path)

    def test_own_host_and_no_header_pass(self):
        self.assertEqual(self._get("/api/categories", "talleres").status_code, 200)
        self.assertEqual(self._get("/api/categories").status_code, 200)

    def test_another_clubs_host_is_refused(self):
        r = self._get("/api/categories", "uchile")
        self.assertEqual(r.status_code, 403)
        self.assertIn("otro club", r.json()["detail"])

    def test_auth_stays_open_so_the_frontend_can_redirect(self):
        self.assertEqual(self._get("/api/auth/me", "uchile").status_code, 200)

    def test_club_without_subdomain_is_not_enforced(self):
        self.talleres.subdomain = None
        self.talleres.save()
        self.assertEqual(self._get("/api/categories", "uchile").status_code, 200)


@override_settings(**PROD)
class HandoffTests(TestCase):
    def setUp(self):
        self.club = Club.objects.create(name="Talleres", subdomain="talleres")
        self.user = club_admin(self.club, "tomas")

    def _handoff(self):
        c = Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(self.user)[0]}",
                   HTTP_X_SLAB_CLUB="uchile")
        r = c.post("/api/auth/handoff")
        self.assertEqual(r.status_code, 200, r.content)
        url = r.json()["url"]
        self.assertTrue(url.startswith("https://talleres.s-lab.cl/login?handoff="))
        return url.split("handoff=", 1)[1]

    def _redeem(self, code, host_club="talleres"):
        return Client(HTTP_X_SLAB_CLUB=host_club).post(
            "/api/auth/handoff/redeem", {"code": code}, content_type="application/json")

    def test_round_trip(self):
        r = self._redeem(self._handoff())
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(body["user"]["id"], self.user.id)
        self.assertEqual(body["membership"]["club"]["subdomain"], "talleres")

    def test_only_on_the_host_it_was_made_for(self):
        self.assertEqual(self._redeem(self._handoff(), "uchile").status_code, 401)
        self.assertEqual(self._redeem(self._handoff(), "").status_code, 401)

    def test_expires_after_a_minute(self):
        code = self._handoff()
        with mock.patch("django.core.signing.time.time", return_value=10**10):
            self.assertEqual(self._redeem(code).status_code, 401)

    def test_tampered_or_inactive(self):
        self.assertEqual(self._redeem("nope").status_code, 401)
        code = self._handoff()
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self._redeem(code).status_code, 401)

    def test_code_for_another_clubs_user_cannot_be_forged_onto_this_host(self):
        other = Club.objects.create(name="U", subdomain="uchile")
        stranger = club_admin(other, "stranger")
        code = signing.dumps({"u": stranger.pk, "s": "talleres"}, salt="other-salt")
        self.assertEqual(self._redeem(code).status_code, 401)
        # Even correctly signed, the user must belong to that club.
        code = signing.dumps({"u": stranger.pk, "s": "talleres"}, salt=HANDOFF_SALT)
        self.assertEqual(self._redeem(code).status_code, 401)

    def test_public_club_only_name_and_logo(self):
        r = Client().get("/api/public/club?subdomain=talleres")
        self.assertEqual(r.json(), {"name": "Talleres", "logo_url": None})
        self.assertEqual(Client().get("/api/public/club?subdomain=nadie").status_code, 404)


class PlatformSubdomainTests(TestCase):
    def setUp(self):
        su = User.objects.create_superuser(username="root", email="r@x.com", password="x")
        self.c = Client(HTTP_AUTHORIZATION=f"Bearer {issue_token(su)[0]}")

    def test_create_suggests_when_blank_and_validates(self):
        r = self.c.post("/api/platform/clubs", {"name": "Club Atlético Talleres"},
                        content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["club"]["subdomain"], "talleres")
        r = self.c.post("/api/platform/clubs", {"name": "Otro", "subdomain": "talleres"},
                        content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Club.objects.filter(name="Otro").exists())

    def test_patch_subdomain(self):
        club = Club.objects.create(name="Talleres", subdomain="talleres")
        r = self.c.patch(f"/api/platform/clubs/{club.id}", {"subdomain": "cat"},
                         content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        club.refresh_from_db()
        self.assertEqual((club.name, club.subdomain), ("Talleres", "cat"))
        r = self.c.patch(f"/api/platform/clubs/{club.id}", {"subdomain": "admin"},
                         content_type="application/json")
        self.assertEqual(r.status_code, 400)


class CorsTests(TestCase):
    def test_every_club_host_is_an_allowed_origin(self):
        import re

        from config.settings import _tenant_base

        base = _tenant_base("https://uchile.s-lab.cl")
        pattern = rf"^https://[a-z0-9-]+\.{re.escape(base)}$"
        self.assertTrue(re.match(pattern, "https://talleres.s-lab.cl"))
        self.assertFalse(re.match(pattern, "https://talleres.s-lab.cl.evil.com"))
        self.assertFalse(re.match(pattern, "https://evil.com/.s-lab.cl"))
        self.assertFalse(re.match(pattern, "http://talleres.s-lab.cl"))
