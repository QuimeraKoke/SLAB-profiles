import uuid

from django.conf import settings
from django.db import models
from django.utils.text import slugify


def _club_logo_upload_path(instance, filename: str) -> str:
    """Per-club logo path so multiple clubs can coexist without collision.
    Extension preserved so PNG / SVG / JPG all work."""
    return f"clubs/{instance.id}/logo/{filename}"


class Club(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    logo = models.ImageField(
        upload_to=_club_logo_upload_path,
        null=True, blank=True,
        help_text=(
            "Logo del club. Aparece en la portada de los reportes PDF "
            "y como cabecera estándar. PNG con fondo transparente o "
            "JPG funcionan bien; ideal ~600px de alto."
        ),
    )
    # The club decides whether its data may be analysed by the AI provider at
    # all (assistants, readiness, report narratives). Off → nothing is sent.
    ai_enabled = models.BooleanField(
        default=True,
        help_text="Permite enviar datos (seudonimizados) al proveedor de IA.",
    )
    # The club's own host: <subdomain>.s-lab.cl (core.tenancy). Null = the
    # club has none yet and its links fall back to FRONTEND_BASE_URL.
    subdomain = models.CharField(
        max_length=63, unique=True, null=True, blank=True,
        help_text="Subdominio del club, p. ej. «talleres» → talleres.s-lab.cl.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.name


class Department(models.Model):
    """Departments are defined once per club (Medical, Physical, Nutritional, ...).

    Categories opt in to the departments they actually run, so the U-8 roster
    doesn't see exam templates designed for the First Team's sports-science staff.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="departments")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80)

    class Meta:
        unique_together = [("club", "name"), ("club", "slug")]
        ordering = ("name",)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.club.name} – {self.name}"


class Category(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="categories")
    name = models.CharField(max_length=80)
    departments = models.ManyToManyField(
        Department,
        related_name="categories",
        blank=True,
        help_text="Departments active for this category. Must belong to the same club.",
    )
    external_config = models.JSONField(
        default=dict, blank=True,
        help_text=(
            "Provider binding for external match-data APIs. Leave empty for "
            "categories not covered by any provider (e.g. academy / youth). "
            "API-Football shape (pulls every competition the team played "
            "that season — league, cup, continental, friendlies): "
            '<code>{"provider": "api_football", "team_id": 257, '
            '"season": 2026}</code>. Optional <code>league_ids</code> '
            "array restricts the sync to specific competitions."
        ),
    )
    load_config = models.JSONField(
        default=dict, blank=True,
        help_text=(
            "Load-monitoring parameters (ACWR, etc.), editable per category. "
            "Empty = system defaults (tot_dist, 7:28 moving average, target "
            "band 0.8–1.3). Shape: "
            '<code>{"acwr": {"variables": [{"field": "tot_dist", '
            '"acute_days": 7, "chronic_days": 28, "method": "moving_avg", '
            '"sweet_low": 0.8, "sweet_high": 1.3, "danger_low": 0.7, '
            '"danger_high": 1.5, "label": "Distancia total", "alert": false, '
            '"severity": "warning"}]}}</code>. method = moving_avg | ewma; add '
            "more entries to monitor several variables."
        ),
    )

    is_senior = models.BooleanField(
        default=False, db_index=True,
        help_text=(
            "The club's first team — the squad that enters competitions with no "
            "age limit. Set exactly one per club. Code used to look for the name "
            '"Primer Equipo" to answer this, which put a club decision somewhere '
            "the club couldn't change it: renaming the category silently broke "
            "which squad received senior fixtures."
        ),
    )
    cohort_year = models.PositiveIntegerField(
        null=True, blank=True, db_index=True,
        help_text=(
            "Birth year of the group this team IS, for age-group teams. The "
            "durable identity: the 2012s are the 2012s in every season, while "
            "the competition they play in changes every year (see TeamSeason). "
            "Leave empty for teams that aren't an age group — first team, "
            "women's squads."
        ),
    )

    class Meta:
        unique_together = ("club", "name")
        verbose_name_plural = "categories"
        permissions = [
            # Feature permission for the Desarrollo + Crecimiento modules. It
            # hangs off Category because both read across cohorts and seasons,
            # which is what a Category now IS — there is no "development" table
            # to own it, and inventing an empty model to host one permission
            # costs more than it explains.
            #
            # ONE codename for both screens on purpose: they answer two halves
            # of the same question (does he play above his age group / where is
            # he in his growth), and splitting them would let someone see the
            # judgement without the context.
            #
            # ⚠️ Granted to NOBODY by default, and that is deliberate. Checked
            # before adding it: `seed_role_groups` resolves group permissions
            # from an explicit `f"{action}_{model}"` list, so `view_development`
            # can never be swept into Editor or Solo Lectura by a re-run.
            # Superusers still pass, via `_has_perm`'s bypass.
            ("view_development", "Puede ver los módulos Desarrollo y Crecimiento"),
            #
            # Comparador de jugadores entre divisiones. Cuelga de Category por
            # la misma razón que el de arriba: lee A TRAVÉS de categorías —un
            # Sub 15 contra un Sub 20 contra la media de su línea en Primer
            # Equipo— y no hay tabla propia que lo aloje.
            #
            # Separado de `view_development` a propósito: aquel responde "¿este
            # chico juega sobre su edad?" con el dato de su propia serie; este
            # expone los valores de CUALQUIER jugador del club a quien lo abra,
            # incluido el plantel profesional. Es una superficie más sensible y
            # merece su propia llave.
            #
            # ⚠️ Otorgado a NADIE por defecto. `seed_role_groups` resuelve los
            # permisos de cada grupo desde una lista explícita de
            # `f"{action}_{model}"`, así que no puede colarse en Editor ni en
            # Solo Lectura por una re-corrida. Superusuario pasa por el bypass
            # de `_has_perm`.
            ("view_player_comparison",
             "Puede ver el comparador de jugadores entre divisiones"),
            #
            # Pantallas de Operativa que sólo usa el Primer Equipo: la carga
            # de GPS por sesión y el MD+2. Al revés que las dos de arriba,
            # SÍ las tienen los grupos de siempre (Editor, Solo Lectura,
            # Administrador) vía `seed_role_groups` — lo que las quita es
            # asignar un rol "… Formativo", que replica al de base sin ellas.
            # Los permisos de Django sólo suman, así que la resta se hace
            # eligiendo el grupo, no negando una llave.
            ("view_gps_upload", "Puede ver la pantalla Cargar GPS"),
            ("view_md2", "Puede ver la pantalla MD+2"),
        ]

    def __str__(self) -> str:
        return f"{self.club.name} – {self.name}"

    def season_bracket(self, season: int):
        """The Bracket this team competes in for `season`, or None.

        Reads the declared `TeamSeason` rather than deriving from
        `cohort_year`: derivation is right 86–100% of the time depending on the
        cohort, and the club has to be able to fix the rest without fighting a
        formula.
        """
        # Read a prefetched `team_seasons` in Python when there is one: calling
        # `.filter()` on a prefetched relation issues a fresh query anyway, so
        # without this branch `prefetch_related("team_seasons__bracket")` is
        # dead weight and the category picker costs one query per team.
        cache = getattr(self, "_prefetched_objects_cache", None) or {}
        if "team_seasons" in cache:
            return next(
                (ts.bracket for ts in self.team_seasons.all() if ts.season == season),
                None,
            )
        ts = self.team_seasons.filter(season=season).select_related("bracket").first()
        return ts.bracket if ts else None

    def season_label_parts(
        self, season: int | None = None, ladder: list | None = None,
    ) -> tuple[str, str]:
        """`(nombre, aclaración)` for `season`. Defaults to the current year.

        The club's vocabulary, decided by the team on 2026-08-26: the first team
        is an **Equipo** (atemporal, its name is its identity), everything else
        is a **Serie** named by birth year. Alongside the serie they asked for a
        small note saying which Sub it is *this* year.

        So the serie leads and the bracket is the aside — the reverse of the
        first cut of this method, which put the bracket first on the grounds that
        it is what staff say out loud. The club chose the durable name as the
        thing you read and the season's rung as the reminder.

        Returned as two pieces rather than one string because the caller decides
        the typography, and one of them cannot: a native `<option>` has no way to
        style part of its text, so the picker joins them while a table can put
        the aside in small grey type.

        Both are needed. `Serie 2014` alone makes a coach translate a birth year
        into an age group in their head; `Sub 12` alone is ambiguous, because in
        2026 the 2008s and the 2009s both play Sub 18 and a list showing "Sub 18"
        twice is unusable.

        Teams that are neither fall back to their stored name, and that is the
        same rule rather than an exception: a team is named after whatever is
        invariant about it. Sub 20 has no cohort for a real reason — its 2026
        appearances are 2006, 2007 and 2008, a genuinely mixed squad.

        The aside is CALCULATED from `season - cohort_year`, walked onto the
        ladder — deliberately not read from the declared `TeamSeason`. Those two
        answer different questions and only one of them can be trusted for a
        label:

          * `TeamSeason` is a fact about which competition the squad ENTERED, so
            it is what event filing must use — a team can and does play up.
          * The aside only says which Sub this serie is THIS year, which is a
            function of arithmetic and needs no row to exist.

        Reading the declared row made the aside disappear the moment a season
        went undeclared. Checked against the real data: calculation and
        declaration agree 14 times out of 14 across 2025 and 2026, while 2027 has
        no declared rows at all — so in January every serie would have shown a
        blank where its Sub goes.

        Pass `ladder` when labelling several teams; otherwise each call fetches
        the 9 reference rows again.
        """
        from django.utils import timezone

        season = season or timezone.now().year
        if self.is_senior:
            return self.name, ""
        if self.cohort_year is None:
            # No cohort, so no arithmetic. The declared season is all there is.
            bracket = self.season_bracket(season)
            return (bracket.name if bracket else self.name), ""

        rungs = ladder if ladder is not None else Bracket.ladder()
        youth = [b for b in rungs if b.age is not None]
        age = season - self.cohort_year
        hint = ""
        if youth and youth[0].age <= age <= youth[-1].age:
            # Inside the ANFP ladder. Outside it there is no competition to
            # name: a serie too young for Sub 11, or one that has aged past
            # Sub 20 into senior football, gets no aside rather than a wrong one.
            bracket = Bracket.for_age(age, rungs)
            if bracket is not None and not bracket.is_senior:
                hint = bracket.name
        return f"Serie {self.cohort_year}", hint

    def season_label(self, season: int | None = None, ladder: list | None = None) -> str:
        """The two parts joined, for plain-text contexts (PDFs, exports, emails).

        Parentheses rather than a separator: the bracket is an aside about the
        season, not a second name.
        """
        name, hint = self.season_label_parts(season, ladder)
        return f"{name} ({hint})" if hint else name


class Bracket(models.Model):
    """A competition age group as the federation publishes it — Sub 15, Primera.

    Deliberately NOT per club: it describes the competition, not who enters it.

    `order` exists because the ANFP ladder HAS GAPS — there is no Sub 17 and no
    Sub 19, so the real progression is 11→12→13→14→15→16→18→20→Primera. Any
    "did this player move up?" arithmetic has to walk `order`, never `age`:
    reading 16→18 as a two-step jump is wrong, and it is the single easiest
    mistake to make with this data (made twice while analysing it on
    2026-08-20). Season-over-season level comparison is wrong for the same
    reason — see PRD_EQUIPO_TEMPORADA.md §6.1.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(
        max_length=20, unique=True,
        help_text="Stable key, e.g. 'sub_15', 'primera'.",
    )
    name = models.CharField(max_length=40, help_text="Shown to users: 'Sub 15'.")
    age = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Nominal age of the bracket. Empty for senior competitions.",
    )
    order = models.PositiveIntegerField(
        unique=True,
        help_text=(
            "Rung on the real ladder, ascending. Consecutive by construction "
            "even where the ages skip (Sub 16 → Sub 18)."
        ),
    )

    class Meta:
        ordering = ["order"]
        verbose_name = "Categoría de competencia"
        verbose_name_plural = "Categorías de competencia"

    def __str__(self) -> str:
        return self.name

    @property
    def is_senior(self) -> bool:
        """A senior competition — Primera, Copa. No nominal age, no cohort maths.

        Deliberately NOT a stored flag: `age is None` already IS the signal, and
        a second column could contradict it. This property exists so callers say
        what they mean instead of open-coding `age is None` (or worse
        `code == "primera"`, which is a hardcoded name and was here before).
        """
        return self.age is None

    @classmethod
    def senior(cls):
        """The senior rung. Top of the ladder, so `order` decides if several."""
        return cls.objects.filter(age__isnull=True).order_by("-order").first()

    @classmethod
    def ladder(cls) -> list["Bracket"]:
        """Every rung, ascending. Pass the result around; it is reference data.

        Not cached at module level on purpose: under `TestCase` a rollback
        removes rows without firing a delete signal, so a process-wide memo
        would serve brackets that no longer exist. Callers that label many teams
        fetch this once and pass it down instead.
        """
        return list(cls.objects.order_by("order"))

    @classmethod
    def for_age(cls, age: int, ladder: list["Bracket"] | None = None):
        """First rung that admits a player of `age` — brackets are a CEILING.

        The one implementation of this rule. It used to exist three times over
        (`backfill_cohorts.bracket_for_age`, `maturation.cohort_label`, and
        inline in `comet_sync`), which is how a ladder with gaps gets read
        inconsistently.

        The gaps are the whole reason it can't be arithmetic: the ANFP runs no
        Sub 17 and no Sub 19, so a 17-year-old plays Sub 18 and a 19-year-old
        plays Sub 20. Falls through to the senior rung when the age is above
        every youth rung.
        """
        rungs = ladder if ladder is not None else cls.ladder()
        for b in rungs:
            if b.age is not None and b.age >= age:
                return b
        return next((b for b in reversed(rungs) if b.age is None), None)


class TeamSeason(models.Model):
    """Which competition a team entered in a given season.

    The bridge that lets one team read correctly across seasons. Before this
    existed, `Player.category` had to be both the working group and the
    competition, and a single mutable field cannot describe two seasons at once:
    on 2026-08-22 the labels matched 93.6% of 2025's participations and 16.8% of
    2026's, because they were a correct 2025 snapshot never rolled forward.
    Rolling them would have fixed 2026 and broken the larger 2025 set.

    `external_config` moves here from `Category` because a provider binding is
    inherently per season — the API-Football shape already carried a `season`
    key inside it, which is what suggested this model in the first place.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="team_seasons",
    )
    season = models.PositiveIntegerField(db_index=True, help_text="Calendar year.")
    bracket = models.ForeignKey(
        Bracket, on_delete=models.PROTECT, related_name="team_seasons",
    )
    external_config = models.JSONField(
        default=dict, blank=True,
        help_text="Per-season provider binding. Same shape Category used.",
    )
    derived = models.BooleanField(
        default=False,
        help_text=(
            "True when a backfill inferred this row instead of a human "
            "declaring it. Lets a correction be told apart from a guess."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["team", "season"], name="uniq_team_season",
            ),
        ]
        ordering = ["-season"]
        verbose_name = "Temporada de equipo"
        verbose_name_plural = "Temporadas de equipo"

    def __str__(self) -> str:
        return f"{self.team.name} · {self.season} → {self.bracket.name}"


class PlayerTeamMembership(models.Model):
    """A player's spell in a team, with dates — the history `Player.category` lacks.

    `Player.category` stays as the pointer to the current team so the ~280 query
    sites that filter on it keep working; this table is what makes the history
    answerable. Without it, moving a player between teams erases that he was
    ever in the other one, and questions like "when did this kid start playing
    up?" can only be reconstructed from match participations — which works, but
    silently loses anyone whose category was edited.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(
        "Player", on_delete=models.CASCADE, related_name="team_memberships",
    )
    team = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="player_memberships",
    )
    since = models.DateField()
    until = models.DateField(
        null=True, blank=True, help_text="Empty = current spell.",
    )
    reason = models.CharField(
        max_length=120, blank=True,
        help_text="Why the spell started: 'traspaso', 'carga inicial'…",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["player", "until"]),
            models.Index(fields=["team", "until"]),
        ]
        ordering = ["player_id", "-since"]
        verbose_name = "Pertenencia a equipo"
        verbose_name_plural = "Pertenencias a equipo"

    def clean(self) -> None:
        super().clean()
        if self.until and self.since and self.until < self.since:
            from django.core.exceptions import ValidationError
            raise ValidationError({"until": "No puede ser anterior a 'desde'."})

    def __str__(self) -> str:
        end = self.until.isoformat() if self.until else "vigente"
        return f"{self.player} · {self.team.name} ({self.since} → {end})"


class Position(models.Model):
    """Soccer positions are defined per club so each team can use its own taxonomy."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="positions")
    name = models.CharField(max_length=80, help_text="e.g. 'Volante Interior'")
    abbreviation = models.CharField(max_length=8, help_text="e.g. 'MC'")
    role = models.CharField(
        max_length=40,
        blank=True,
        help_text="Optional grouping shown above the name, e.g. 'Mediocampista'.",
    )
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [("club", "abbreviation"), ("club", "name")]
        ordering = ("sort_order", "abbreviation")

    def __str__(self) -> str:
        return f"{self.abbreviation} – {self.name}"


class StaffMembership(models.Model):
    """Scopes a Django user to one club and a subset of its categories/departments.

    A user without a StaffMembership (typically the platform admin) sees
    everything via the API. A user with a membership is filtered to their club,
    and within that club to the chosen categories and departments — unless the
    `all_categories` / `all_departments` flag is set, in which case the
    explicit M2M list is ignored.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_membership",
    )
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="memberships")

    all_categories = models.BooleanField(
        default=False,
        help_text="If checked, the user has access to every category in this club, "
        "including ones added later. The categories list below is ignored.",
    )
    categories = models.ManyToManyField(
        Category,
        blank=True,
        related_name="staff_memberships",
        help_text="Specific categories the user has access to. Ignored if 'All categories' is checked.",
    )

    all_departments = models.BooleanField(
        default=False,
        help_text="If checked, the user has access to every department in this club, "
        "including ones added later. The departments list below is ignored.",
    )
    departments = models.ManyToManyField(
        Department,
        blank=True,
        related_name="staff_memberships",
        help_text="Specific departments the user has access to. Ignored if 'All departments' is checked.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.user} @ {self.club}"


class AccountSecurity(models.Model):
    """Password state of a login, kept off the User row (which is Django's).

    `must_change_password` is set whenever someone else chose the password —
    the welcome email's temporary one, or a manager's reset — and cleared when
    the user picks their own; until then the app only shows the change screen.
    `reset_sent_at` throttles "Olvidé mi contraseña" emails per account.
    Users without a row (everyone created before this existed) owe nothing.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="account_security",
    )
    must_change_password = models.BooleanField(default=False)
    reset_sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"{self.user} (cambiar contraseña: {self.must_change_password})"


class Player(models.Model):
    SEX_MALE = "M"
    SEX_FEMALE = "F"
    SEX_CHOICES = [
        (SEX_MALE, "Masculino"),
        (SEX_FEMALE, "Femenino"),
    ]

    # Player availability status. Derived (cached) from open Episodes on
    # episodic templates — see exams.signals + the episode lifecycle.
    # Stages are ordered worst → best; the cache always reflects the WORST
    # stage across the player's open episodes.
    STATUS_INJURED = "injured"
    STATUS_RECOVERY = "recovery"
    STATUS_REINTEGRATION = "reintegration"
    STATUS_AVAILABLE = "available"
    STATUS_CHOICES = [
        (STATUS_INJURED, "Lesionado"),
        (STATUS_RECOVERY, "Recuperación"),
        (STATUS_REINTEGRATION, "Return to Train"),
        (STATUS_AVAILABLE, "Disponible"),
    ]
    # Ordered worst (lowest rank) to best (highest rank). Used by the
    # signal that recomputes a player's status from open episodes.
    STATUS_RANK = {
        STATUS_INJURED: 0,
        STATUS_RECOVERY: 1,
        STATUS_REINTEGRATION: 2,
        STATUS_AVAILABLE: 3,
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="players")
    position = models.ForeignKey(
        Position,
        on_delete=models.SET_NULL,
        related_name="players",
        null=True,
        blank=True,
    )
    first_name = models.CharField(max_length=80)
    middle_name = models.CharField(
        max_length=80, blank=True,
        help_text="Segundo nombre. Optional — Spanish full names often use both.",
    )
    last_name = models.CharField(max_length=80)
    second_last_name = models.CharField(
        max_length=80, blank=True,
        help_text="Segundo apellido. Optional — common in Spanish naming convention.",
    )
    date_of_birth = models.DateField(null=True, blank=True)
    sex = models.CharField(
        max_length=1, choices=SEX_CHOICES, blank=True,
        help_text="Used by clinical reference formulas (e.g. anthropometric calculations).",
    )
    national_id = models.CharField(
        max_length=40, blank=True, db_index=True,
        help_text="National ID (e.g. RUT in Chile, DNI in Argentina). Free-form to support any format.",
    )
    nationality = models.CharField(
        max_length=80,
        blank=True,
        help_text="Free-form, e.g. 'Chile'. We can promote this to an FK later.",
    )
    PREFERRED_FOOT_RIGHT = "right"
    PREFERRED_FOOT_LEFT = "left"
    PREFERRED_FOOT_BOTH = "both"
    PREFERRED_FOOT_CHOICES = [
        (PREFERRED_FOOT_RIGHT, "Derecho"),
        (PREFERRED_FOOT_LEFT, "Izquierdo"),
        (PREFERRED_FOOT_BOTH, "Ambos"),
    ]
    preferred_foot = models.CharField(
        max_length=8, choices=PREFERRED_FOOT_CHOICES, blank=True,
        help_text="Pie hábil. Used for scouting / tactical context.",
    )
    secondary_position = models.ForeignKey(
        Position,
        on_delete=models.SET_NULL,
        related_name="players_secondary",
        null=True,
        blank=True,
        help_text="A second position the player can fill, in addition to `position`.",
    )
    photo_url = models.URLField(
        max_length=500, blank=True,
        help_text=(
            "Public URL of the player's headshot when it lives on an external "
            "CDN (API-Football). Prefer `photo`: an external link can break."
        ),
    )
    # A copy in SLAB's own storage (private bucket, signed URLs). Wins over
    # `photo_url`. Filled by the formativo sync from the club's player sheet
    # (`exams.formativo_jugadores`), whose Drive links are not a CDN — a
    # changed permission or a rate limit would blank every ficha.
    photo = models.FileField(upload_to="players/photos/", blank=True)
    # Cached "latest known" anthropometric values. Updated automatically when
    # an exam template field marks itself as `writes_to_player_field` (see
    # exams.models.TemplateField). Manually editable in admin as a fallback.
    current_weight_kg = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True,
        help_text="Latest known weight in kilograms.",
    )
    current_height_cm = models.DecimalField(
        max_digits=5, decimal_places=1, null=True, blank=True,
        help_text="Latest known height in centimeters.",
    )
    is_active = models.BooleanField(default=True)
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default=STATUS_AVAILABLE,
        db_index=True,
        help_text=(
            "Cached availability status — recomputed from open episodes on "
            "episodic exam templates. Worst stage across all open episodes wins."
        ),
    )
    legacy_raw = models.JSONField(
        default=dict, blank=True,
        help_text=(
            "Verbatim copy of the source row(s) from a legacy system this player "
            "was migrated from. Populated by `manage.py migrate_legacy_data`; "
            "should be empty for players created directly in SLAB. Lets us re-run "
            "a migration with a refined mapping without re-querying the source."
        ),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def age(self) -> int | None:
        """Age in years from date_of_birth, or None when unknown."""
        if not self.date_of_birth:
            return None
        from datetime import date
        today = date.today()
        years = today.year - self.date_of_birth.year
        if (today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day):
            years -= 1
        return years

    @property
    def photo_src(self) -> str | None:
        """What to show: our stored copy (a signed URL), else the external
        link, else None."""
        if self.photo:
            try:
                return self.photo.url
            except (ValueError, AttributeError):
                pass
        return self.photo_url or None

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}"


class PlayerCallUp(models.Model):
    """A player 'called up' to a category other than their home one.

    A player's HOME category stays `Player.category` (unchanged FK). A call-up
    is an *additive, flagged* secondary membership — e.g. a SUB-20 groomed for /
    training with the Primer Equipo. Semantics (see PLAYER_CALLUP_STRATEGY.md):

    * **Equal access** — the call-up category's staff get the same working
      access to the player as to their home players (`api.scoping.scope_players`
      widens to include active call-ups).
    * **Shown flagged** — the player appears in the call-up category's roster /
      views with a badge, never unbadged.
    * **Not counted** — the player is NOT folded into the call-up category's
      team stats (counts stay home-category only, i.e. the plain `category=`
      filter, which excludes call-ups by construction).

    Additive: an empty table means zero behavior change anywhere.
    """

    STATUS_CALL_UP = "call_up"
    STATUS_PROMOTION = "promotion_track"
    STATUS_CHOICES = [
        (STATUS_CALL_UP, "Convocado"),
        (STATUS_PROMOTION, "Proyección (listo para subir)"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="call_ups",
    )
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="called_up_players",
        help_text="Category the player is called up TO (must differ from the "
                  "player's home category).",
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_CALL_UP,
    )
    active = models.BooleanField(
        default=True, db_index=True,
        help_text="Inactive call-ups drop the player from the category's access "
                  "+ views (history kept).",
    )
    since = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(
        "auth.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="created_call_ups",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["player", "category"], name="uniq_player_callup_category",
            ),
        ]
        indexes = [models.Index(fields=["category", "active"])]

    def clean(self) -> None:
        super().clean()
        if (
            self.player_id and self.category_id
            and self.player.category_id == self.category_id
        ):
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "category": "La categoría de convocatoria debe ser distinta a la "
                            "categoría principal del jugador.",
            })

    def __str__(self) -> str:
        return f"{self.player} → {self.category} ({self.get_status_display()})"


class PlayerAlias(models.Model):
    """Alternate identifiers a player can be matched by during bulk ingest.

    Three flavors:
      * `nickname` — what staff calls the player (e.g. "Pep", "Cuti").
      * `squad_number` — jersey number; useful for testing-day spreadsheets that
        identify by number rather than name.
      * `external_id` — stable identifier from a third-party system. The
        `source` field tags which system (e.g. Catapult, Wimu).
    """

    KIND_NICKNAME = "nickname"
    KIND_SQUAD_NUMBER = "squad_number"
    KIND_EXTERNAL_ID = "external_id"
    KIND_CHOICES = [
        (KIND_NICKNAME, "Nickname"),
        (KIND_SQUAD_NUMBER, "Squad number"),
        (KIND_EXTERNAL_ID, "External ID"),
    ]

    SOURCE_MANUAL = "manual"
    SOURCE_CATAPULT = "catapult"
    SOURCE_WIMU = "wimu"
    SOURCE_WYSCOUT = "wyscout"
    SOURCE_CHOICES = [
        (SOURCE_MANUAL, "Manual"),
        (SOURCE_CATAPULT, "Catapult"),
        (SOURCE_WIMU, "Wimu"),
        (SOURCE_WYSCOUT, "Wyscout"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(Player, on_delete=models.CASCADE, related_name="aliases")
    kind = models.CharField(max_length=24, choices=KIND_CHOICES)
    source = models.CharField(
        max_length=24,
        choices=SOURCE_CHOICES,
        default=SOURCE_MANUAL,
        help_text="Only meaningful for external IDs (Catapult, Wimu, ...).",
    )
    value = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "player alias"
        verbose_name_plural = "player aliases"
        constraints = [
            models.UniqueConstraint(
                fields=["player", "kind", "source", "value"],
                name="unique_player_alias",
            ),
        ]
        indexes = [
            models.Index(fields=["kind", "source", "value"]),
        ]

    def clean(self):
        """Enforce per-club uniqueness for external IDs from the same source.

        A Catapult ID, for example, must resolve to exactly one player within
        a club. Nicknames and squad numbers can collide across players (different
        kids called "Pep") so we don't enforce uniqueness on those.
        """
        from django.core.exceptions import ValidationError

        if self.kind == self.KIND_EXTERNAL_ID and self.player_id and self.value:
            club_id = self.player.category.club_id
            collision = (
                PlayerAlias.objects.filter(
                    kind=self.KIND_EXTERNAL_ID,
                    source=self.source,
                    value=self.value,
                    player__category__club_id=club_id,
                )
                .exclude(pk=self.pk)
                .exists()
            )
            if collision:
                raise ValidationError(
                    f"Another player in this club already has external ID "
                    f"'{self.value}' from source '{self.source}'."
                )

    def __str__(self) -> str:
        return f"{self.get_kind_display()}: {self.value}"


class Contract(models.Model):
    """A player's contractual agreement with the club.

    Multiple contracts per player (history-aware: renewals, loans, youth-to-pro
    promotions, etc.). The "current" contract is the row whose
    `start_date <= today <= end_date`. Most fields mirror the Airtable view
    the team already uses (Inicio Contrato, Fin Contrato, Porcentaje Contrato,
    Total Bruto, Bono Fijo, Bono Variable, Aumento, Opción Compra, Cláusula
    Salida, Opción Renovación). The bonus / option / clause columns are kept
    as free-text because the team's existing workflow is "NO" or a description
    rather than structured numbers.
    """

    TYPE_PERMANENT = "permanent"
    TYPE_LOAN_IN = "loan_in"
    TYPE_LOAN_OUT = "loan_out"
    TYPE_YOUTH = "youth"
    TYPE_CHOICES = [
        (TYPE_PERMANENT, "Permanente"),
        (TYPE_LOAN_IN, "Préstamo (entra)"),
        (TYPE_LOAN_OUT, "Préstamo (cedido)"),
        (TYPE_YOUTH, "Cantera / juvenil"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="contracts"
    )
    contract_type = models.CharField(
        max_length=20, choices=TYPE_CHOICES, default=TYPE_PERMANENT,
    )

    # Term
    start_date = models.DateField(help_text="Inicio Contrato")
    end_date = models.DateField(
        help_text="Fin Contrato. UI displays as 'TT YYYY' from end_date.year."
    )
    signing_date = models.DateField(null=True, blank=True)

    # Money
    ownership_percentage = models.DecimalField(
        max_digits=4, decimal_places=2, default=1,
        help_text="Porcentaje Contrato. 1.00 = club is full owner; 0.75 = co-owned.",
    )
    total_gross_amount = models.DecimalField(
        max_digits=15, decimal_places=2, null=True, blank=True,
        help_text="Total Bruto del contrato.",
    )
    salary_currency = models.CharField(
        max_length=3, default="CLP",
        help_text="ISO currency code: CLP, USD, EUR, …",
    )

    # Free-text columns mirroring the team's existing Airtable conventions.
    # 'NO' (or empty) = does not apply; otherwise free description.
    fixed_bonus = models.TextField(
        blank=True, help_text="Bono Fijo. Ej. 'USD 60.000 por clasificar a Libertadores'.",
    )
    variable_bonus = models.TextField(
        blank=True, help_text="Bono Variable. Ej. 'USD 2.000 si juega 70% minutos del mes'.",
    )
    salary_increase = models.TextField(
        blank=True, help_text="Aumento. Ej. '15% del salario en caso de renovación'.",
    )
    purchase_option = models.TextField(
        blank=True, help_text="Opción de Compra. 'NO' o monto/condiciones.",
    )
    release_clause = models.TextField(
        blank=True, help_text="Cláusula de Salida. 'NO' o monto.",
    )
    renewal_option = models.TextField(
        blank=True, help_text="Opción de Renovación. 'NO', 'SI', condiciones, etc.",
    )

    # Provenance
    agent_name = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    legacy_raw = models.JSONField(
        default=dict, blank=True,
        help_text="Source row(s) from a legacy system this contract was migrated from.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-end_date", "-start_date")
        indexes = [
            models.Index(fields=["player", "end_date"]),
        ]

    @property
    def season_label(self) -> str:
        """'TT YYYY' label for `end_date`, matching the team's convention."""
        return f"TT {self.end_date.year}"

    def __str__(self) -> str:
        return f"{self.player} · {self.start_date} → {self.season_label} ({self.get_contract_type_display()})"


class DailyNote(models.Model):
    """A note captured in the morning planning meeting (the "Daily").

    The medical/physical/nutrition/psych staff meet every morning to plan
    each player's day. Each note belongs to one player + meeting date and
    is tagged with the department (área) that raised it, so the outcome of
    the meeting ("la pauta del día") stays in the platform instead of on
    the whiteboard — and it's recorded who entered it.

    `kind` splits two uses of the same machinery: 'pauta' (the meeting's
    per-day outcome, shown on /daily and the profile's Pauta del día card)
    and 'plan' (the player's ongoing work plan — medium-term guidance per
    área, shown only on the profile's Plan de trabajo card).
    """

    KIND_PAUTA = "pauta"
    KIND_PLAN = "plan"
    KIND_CHOICES = [
        (KIND_PAUTA, "Pauta del día"),
        (KIND_PLAN, "Plan de trabajo"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="daily_notes",
    )
    department = models.ForeignKey(
        Department, on_delete=models.PROTECT, related_name="daily_notes",
        null=True, blank=True,
        help_text="Área that raised the note (Médico, Físico, Nutrición, ...). "
                  "Empty = general/cross-department.",
    )
    kind = models.CharField(
        max_length=16, choices=KIND_CHOICES, default=KIND_PAUTA, db_index=True,
    )
    date = models.DateField(
        db_index=True, help_text="Meeting day the note belongs to.",
    )
    text = models.TextField()
    created_by = models.ForeignKey(
        "auth.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="daily_notes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["date", "player"]),
        ]

    def __str__(self) -> str:
        area = self.department.name if self.department else "General"
        return f"{self.date} · {self.player} · {area}: {self.text[:40]}"


class KineDailyEntry(models.Model):
    """A kinesiology daily-tracking row for a player (the "Plan kinésico").

    Mirrors the physios' spreadsheet ("JUGADORES ALERTA/LESIONADOS"): one row
    per (player, day) capturing what the player did — Clínica, Gimnasio,
    Cancha — plus the day's kinesic objective and which physio is in charge.
    Surfaced + edited inline in the Daily view. Injured players are shown
    automatically (a must); other players can be added optionally.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name="kine_daily_entries",
    )
    date = models.DateField(db_index=True, help_text="Day this plan belongs to.")
    clinica = models.CharField(max_length=200, blank=True)
    gimnasio = models.CharField(max_length=200, blank=True)
    cancha = models.CharField(max_length=200, blank=True)
    # "Objetivo Diario Kinésico"
    objetivo = models.CharField(max_length=300, blank=True)
    # "Kinesiólogo a cargo" — free-form initials (e.g. "NP/JC").
    kinesiologo = models.CharField(max_length=120, blank=True)
    created_by = models.ForeignKey(
        "auth.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="kine_daily_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("date", "player__last_name")
        constraints = [
            models.UniqueConstraint(
                fields=["date", "player"], name="uniq_kine_entry_per_player_day",
            ),
        ]
        indexes = [
            models.Index(fields=["date", "player"]),
        ]

    def __str__(self) -> str:
        return f"{self.date} · {self.player} · kinésico"
