from django.db import models
from django.utils import timezone


class SystemAnnouncement(models.Model):
    class LevelChoices(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning (Maintenance)"
        DANGER = "danger", "Critical"

    message = models.TextField()
    level = models.CharField(
        max_length=10, choices=LevelChoices.choices, default="info"
    )
    starts_at = models.DateTimeField(default=timezone.now, blank=False, null=False)
    ends_at = models.DateTimeField(blank=True, null=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"[{self.get_level_display()}] {self.message[:40]}..."
