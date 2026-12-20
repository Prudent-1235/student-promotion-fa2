from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.TextChoices):
    ADMIN = "ADMIN", "Administrator"
    REGISTRAR = "REGISTRAR", "Registrar"
    HOD = "HOD", "Head of Department"
    LECTURER = "LECTURER", "Lecturer"
    STUDENT = "STUDENT", "Student"


class User(AbstractUser):
    """Application user. Passwords are hashed by Django (PBKDF2-SHA256 by default)."""

    role = models.CharField(max_length=12, choices=Role.choices, db_index=True)
    department = models.ForeignKey(
        "academics.Department", null=True, blank=True, on_delete=models.PROTECT, related_name="staff",
        help_text="Required for Heads of Department and lecturers.",
    )
    must_change_password = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                check=models.Q(role__in=[r.value for r in Role]), name="user_role_valid"),
        ]

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def is_admin_role(self):
        return self.role == Role.ADMIN


class AuditLog(models.Model):
    """Append-only record of security-relevant and workflow actions."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_entries")
    actor_role = models.CharField(max_length=12, blank=True)
    action = models.CharField(max_length=60, db_index=True)
    object_type = models.CharField(max_length=60, blank=True)
    object_id = models.CharField(max_length=60, blank=True)
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.summary}"
