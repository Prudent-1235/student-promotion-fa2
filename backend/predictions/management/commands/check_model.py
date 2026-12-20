"""Shows where the app looks for the exported model and whether it loads.

    python manage.py check_model

It prints the absolute paths, whether each file exists, and the result of the same verified load the
web app uses (checksum, version, feature schema and labels). It changes nothing.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from predictions import mlservice


class Command(BaseCommand):
    help = "Print the resolved model paths, whether each file exists, and whether the model loads."

    def handle(self, *args, **options):
        self.stdout.write(f"Project folder: {settings.PROJECT_ROOT}")
        self.stdout.write(f"MODEL_DIR:      {settings.MODEL_DIR}")
        for label, path in mlservice.artifact_paths():
            state = "found" if path.exists() else "MISSING"
            self.stdout.write(f"{label + ':':17} {path}  [{state}]")
        mlservice.reset_cache()
        health = mlservice.model_health()
        if not health["ok"]:
            raise CommandError(f"Model does not load: {health['error']}")
        meta = health["metadata"]
        self.stdout.write(self.style.SUCCESS(
            f"Model loads and is verified: {meta.get('algorithm')} v{meta.get('model_version')}."))
