"""Test helpers shared across apps."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from core.models import StaffMembership


def club_admin(club, username: str = "admin", *, categories=(), all_categories: bool = False,
               all_departments: bool = True):
    """A club user holding every permission — the club-side stand-in for what
    tests used to do with a superuser plus a membership.

    Superusers are platform accounts and the API refuses them on club
    endpoints (`api.auth.is_platform_admin`), so a test that works *inside* a
    club needs a regular user. Returned fresh from the DB so Django's
    permission cache sees the grants.
    """
    User = get_user_model()
    user = User.objects.create_user(username=username, email=f"{username}@x.com", password="x")
    user.user_permissions.set(Permission.objects.all())
    m = StaffMembership.objects.create(user=user, club=club, all_categories=all_categories,
                                       all_departments=all_departments)
    if categories:
        m.categories.add(*categories)
    return User.objects.get(pk=user.pk)
