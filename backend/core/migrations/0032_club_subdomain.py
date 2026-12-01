"""Club.subdomain + a subdomain for every existing club.

The two clubs that already had a host keep it (uchile.s-lab.cl,
demo.s-lab.cl); the rest get one from their name, the same rule as
core.tenancy.suggest (frozen here so the migration doesn't follow later
changes to it).
"""
from django.db import migrations, models
from django.utils.text import slugify

KNOWN = {
    "Universidad de Chile": "uchile",
    "Selección Chilena": "demo",
}
RESERVED = {"admin", "api", "app", "backend", "cdn", "dev", "ftp", "mail", "smtp",
            "staging", "static", "status", "www"}
NOISE = {"club", "atletico", "deportivo", "deportes", "social", "cd", "ca", "fc",
         "cf", "csd", "sad", "de", "del", "y"}


def backfill(apps, schema_editor):
    Club = apps.get_model("core", "Club")
    used = set(Club.objects.exclude(subdomain=None).values_list("subdomain", flat=True))
    clubs = list(Club.objects.filter(subdomain=None).order_by("created_at"))
    # Known hosts first so a name-derived one can't take them.
    clubs.sort(key=lambda c: c.name not in KNOWN)
    for club in clubs:
        base = KNOWN.get(club.name)
        if base is None or base in used:
            words = slugify(club.name).split("-")
            core_words = [w for w in words if w and w not in NOISE] or [w for w in words if w]
            base = "-".join(core_words)[:55].strip("-") or "club"
            if base in RESERVED:
                base = f"{base}-club"
        sub, n = base, 2
        while sub in used:
            sub, n = f"{base}-{n}", n + 1
        used.add(sub)
        club.subdomain = sub
        club.save(update_fields=["subdomain"])


class Migration(migrations.Migration):
    dependencies = [("core", "0031_club_ai_enabled")]

    operations = [
        migrations.AddField(
            model_name="club",
            name="subdomain",
            field=models.CharField(
                blank=True, max_length=63, null=True, unique=True,
                help_text="Subdominio del club, p. ej. «talleres» → talleres.s-lab.cl.",
            ),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
