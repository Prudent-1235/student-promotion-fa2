from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q, F

LEVEL_CHOICES = [(5, "Level 5"), (6, "Level 6"), (7, "Level 7")]
SEMESTER_CHOICES = [(1, "Semester 1"), (2, "Semester 2")]
YEAR_VALIDATOR_HELP = "Academic year in the form 2025/2026."


class Department(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=120, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Programme(models.Model):
    """Programme names must match the names the model was trained on (see model metadata)."""
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=120, unique=True)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="programmes")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Module(models.Model):
    """Created by the Head of Department of the owning department. Lecturers cannot create modules."""
    code = models.CharField(max_length=12)
    title = models.CharField(max_length=150)
    credits = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(60)])
    level = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES)
    academic_year = models.CharField(max_length=9, help_text=YEAR_VALIDATOR_HELP)
    semester = models.PositiveSmallIntegerField(choices=SEMESTER_CHOICES)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="modules")
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="modules")
    lecturer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="taught_modules", limit_choices_to={"role": "LECTURER"})
    is_compulsory = models.BooleanField(default=True, help_text="Part of the compulsory curriculum for this programme, level and year.")
    is_core = models.BooleanField(default=False, help_text="A core module: failing it counts as a core failure.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["academic_year", "level", "semester", "code"]
        constraints = [
            models.UniqueConstraint(fields=["code", "academic_year"], name="module_code_unique_per_year"),
            models.CheckConstraint(check=Q(credits__gte=1, credits__lte=60), name="module_credits_range"),
            models.CheckConstraint(check=Q(level__in=[5, 6, 7]), name="module_level_valid"),
            models.CheckConstraint(check=Q(semester__in=[1, 2]), name="module_semester_valid"),
            models.CheckConstraint(check=Q(academic_year__regex=r"^[0-9]{4}/[0-9]{4}$"), name="module_year_format"),
        ]

    def __str__(self):
        return f"{self.code} ({self.title})"


class Student(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="student_profile")
    reg_number = models.CharField(max_length=20, unique=True)
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="students")
    level = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES)
    academic_year = models.CharField(max_length=9, help_text=YEAR_VALIDATOR_HELP)
    is_synthetic = models.BooleanField(default=False, help_text="Demonstration record created by the seed command.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["reg_number"]
        constraints = [
            models.CheckConstraint(check=Q(level__in=[5, 6, 7]), name="student_level_valid"),
            models.CheckConstraint(check=Q(academic_year__regex=r"^[0-9]{4}/[0-9]{4}$"), name="student_year_format"),
        ]

    def __str__(self):
        return f"{self.reg_number} {self.user.get_full_name()}"

    def eligible_modules(self):
        return Module.objects.filter(programme=self.programme, level=self.level, academic_year=self.academic_year)


class Enrollment(models.Model):
    """A student's registration for one module. A student registers once per module."""
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="enrollments")
    module = models.ForeignKey(Module, on_delete=models.PROTECT, related_name="enrollments")
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["module__semester", "module__code"]
        constraints = [models.UniqueConstraint(fields=["student", "module"], name="enrollment_once_per_module")]

    def __str__(self):
        return f"{self.student.reg_number} → {self.module.code}"


class MarkSheet(models.Model):
    """The lecturer's submission of a module's marks and the HoD's review of it."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted to HoD"
        RETURNED = "RETURNED", "Returned to lecturer"
        FORWARDED = "FORWARDED", "Forwarded to Registrar and Administrator"

    module = models.OneToOneField(Module, on_delete=models.PROTECT, related_name="marksheet")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    revision = models.PositiveIntegerField(default=1)
    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    return_reason = models.TextField(blank=True)
    forwarded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(check=Q(status__in=["DRAFT", "SUBMITTED", "RETURNED", "FORWARDED"]), name="marksheet_status_valid"),
            models.CheckConstraint(check=~Q(status="RETURNED") | ~Q(return_reason=""), name="marksheet_return_needs_reason"),
        ]

    def __str__(self):
        return f"{self.module.code} marks ({self.get_status_display()})"

    @property
    def editable(self):
        return self.status in (self.Status.DRAFT, self.Status.RETURNED)


class ModuleResult(models.Model):
    """Marks for one registration: CAT 0–40, summative assessment 0–60, final = CAT + SA."""
    enrollment = models.OneToOneField(Enrollment, on_delete=models.PROTECT, related_name="result")
    cat = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True,
                              validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("40"))])
    sa = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True,
                             validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("60"))])
    final = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True, editable=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(check=Q(cat__isnull=True) | Q(cat__gte=0, cat__lte=40), name="result_cat_range"),
            models.CheckConstraint(check=Q(sa__isnull=True) | Q(sa__gte=0, sa__lte=60), name="result_sa_range"),
            models.CheckConstraint(
                check=(Q(cat__isnull=True) | Q(sa__isnull=True)) & Q(final__isnull=True)
                | Q(cat__isnull=False, sa__isnull=False, final=F("cat") + F("sa")),
                name="result_final_is_cat_plus_sa"),
        ]

    def save(self, *args, **kwargs):
        self.final = (self.cat + self.sa) if self.cat is not None and self.sa is not None else None
        if "update_fields" in kwargs and kwargs["update_fields"] is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"final"}
        super().save(*args, **kwargs)

    @property
    def complete(self):
        return self.final is not None


class YearRecord(models.Model):
    """Registrar-maintained semester summary inputs that do not come from module marks."""
    student = models.ForeignKey(Student, on_delete=models.PROTECT, related_name="year_records")
    academic_year = models.CharField(max_length=9, help_text=YEAR_VALIDATOR_HELP)
    attendance = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True,
                                     validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
                                     help_text="Attendance percentage for the year (0–100).")
    previous_repeats = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(10)])
    reassessment_modules = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(20)])
    evidence_note = models.CharField(max_length=255, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "academic_year"], name="year_record_once_per_year"),
            models.CheckConstraint(check=Q(attendance__isnull=True) | Q(attendance__gte=0, attendance__lte=100), name="year_attendance_range"),
            models.CheckConstraint(check=Q(previous_repeats__isnull=True) | Q(previous_repeats__lte=10), name="year_repeats_range"),
            models.CheckConstraint(check=Q(reassessment_modules__isnull=True) | Q(reassessment_modules__lte=20), name="year_reassessment_range"),
        ]

    def __str__(self):
        return f"{self.student.reg_number} {self.academic_year}"
