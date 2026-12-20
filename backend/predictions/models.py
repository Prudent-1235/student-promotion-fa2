from django.conf import settings
from django.db import models
from django.db.models import Q

LABELS = [("PROMOTED", "Promoted"), ("REPEAT", "Repeat"), ("REVIEW", "Review")]


class PredictionBatch(models.Model):
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    scope = models.CharField(max_length=200)
    total = models.PositiveIntegerField(default=0)
    scored = models.PositiveIntegerField(default=0)
    not_scored = models.PositiveIntegerField(default=0)
    # Students in the selection who did not meet the conditions for a prediction (no Prediction is recorded
    # for them): [{"student_id", "reg_number", "name", "programme", "level", "reasons": [...]}, ...]
    skipped = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Batch {self.pk} ({self.scope})"


class Prediction(models.Model):
    """One versioned recommendation for a student and academic year.

    The full input snapshot and its SHA-256 are stored so the Registrar and Administrator decide on
    exactly what was scored. Any later change to marks, registrations or year inputs marks it STALE.
    """

    class Status(models.TextChoices):
        NOT_SCORED = "NOT_SCORED", "Not scored"
        PENDING = "PENDING", "Awaiting Registrar"
        CONFIRMED = "CONFIRMED", "Confirmed by Registrar"
        RETURNED = "RETURNED", "Returned"
        APPROVED = "APPROVED", "Approved and published"
        STALE = "STALE", "Stale (inputs changed)"

    student = models.ForeignKey("academics.Student", on_delete=models.PROTECT, related_name="predictions")
    academic_year = models.CharField(max_length=9)
    version = models.PositiveIntegerField()
    batch = models.ForeignKey(PredictionBatch, null=True, blank=True, on_delete=models.SET_NULL, related_name="predictions")
    status = models.CharField(max_length=10, choices=Status.choices, db_index=True)
    reason = models.TextField(blank=True, help_text="Why the record was not scored, or why it became stale.")
    input_snapshot = models.JSONField(default=dict)
    input_hash = models.CharField(max_length=64)
    model_version = models.CharField(max_length=20, blank=True)
    model_sha256 = models.CharField(max_length=64, blank=True)
    predicted_label = models.CharField(max_length=10, choices=LABELS, blank=True)
    scores = models.JSONField(default=dict, blank=True)
    top_score = models.FloatField(null=True, blank=True)
    review_action = models.CharField(max_length=255, blank=True)
    drift_warnings = models.JSONField(default=list, blank=True)
    final_outcome = models.CharField(max_length=10, choices=LABELS, blank=True,
                                     help_text="Outcome confirmed by the Registrar (may differ from the recommendation, with evidence).")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["student", "academic_year", "version"], name="prediction_version_unique"),
            models.CheckConstraint(check=Q(status__in=["NOT_SCORED", "PENDING", "CONFIRMED", "RETURNED", "APPROVED", "STALE"]),
                                   name="prediction_status_valid"),
            models.CheckConstraint(check=~Q(status="NOT_SCORED") | ~Q(reason=""), name="not_scored_needs_reason"),
            models.CheckConstraint(check=Q(status="NOT_SCORED") | Q(status="STALE") | Q(status="RETURNED") | ~Q(predicted_label=""),
                                   name="scored_needs_label"),
            models.CheckConstraint(check=~Q(status="APPROVED") | (~Q(final_outcome="") & Q(confirmed_at__isnull=False)),
                                   name="approved_needs_registrar_confirmation"),
        ]
        indexes = [models.Index(fields=["student", "academic_year", "-version"])]

    def __str__(self):
        return f"{self.student.reg_number} {self.academic_year} v{self.version} {self.status}"

    @property
    def is_scored(self):
        return bool(self.predicted_label)

    @property
    def sorted_scores(self):
        return sorted(self.scores.items(), key=lambda kv: -kv[1])


class PredictionDecision(models.Model):
    """Every confirm, return and approval, with the actor's evidence or justification."""

    class Action(models.TextChoices):
        CONFIRM = "CONFIRM", "Registrar confirmed"
        REGISTRAR_RETURN = "REG_RETURN", "Registrar returned"
        APPROVE = "APPROVE", "Administrator approved and published"
        ADMIN_RETURN = "ADM_RETURN", "Administrator returned"
        STALE = "STALE", "Marked stale"

    prediction = models.ForeignKey(Prediction, on_delete=models.PROTECT, related_name="decisions")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=10, choices=Action.choices)
    note = models.TextField(help_text="Evidence or justification.")
    final_outcome = models.CharField(max_length=10, choices=LABELS, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.CheckConstraint(check=~Q(note=""), name="decision_needs_note")]
