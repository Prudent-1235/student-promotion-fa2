import logging
import os
import sys

from django.apps import AppConfig

log = logging.getLogger("promotion")


class PredictionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "predictions"

    def ready(self):
        # Validate the model once when the web server starts, so a missing, altered or incompatible
        # artifact is reported in the server log straight away and not only at the first prediction.
        if "runserver" in sys.argv:
            # With the auto-reloader only the child process (RUN_MAIN=true) serves pages.
            serving = os.environ.get("RUN_MAIN") == "true" or "--noreload" in sys.argv
        else:
            serving = bool(os.environ.get("FA2_WSGI"))
        if not serving:
            return
        from . import mlservice
        health = mlservice.model_health()
        if health["ok"]:
            meta = health["metadata"]
            log.info("Startup check: model %s (%s) verified and ready.", meta.get("model_version"), meta.get("algorithm"))
        else:
            log.error("Startup check: prediction is unavailable. %s", health["error"])
