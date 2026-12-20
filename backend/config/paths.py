"""Turns path settings from `.env` into absolute paths.

A relative value such as `MODEL_DIR=model` would otherwise be read from whatever folder the server was
started in (usually `backend/`), so the app would look for `backend/model/` and report the model missing.
Every relative value is therefore read from the project root (the folder that holds `backend/` and
`model/`). Empty values and surrounding quotes are ignored, so `MODEL_DIR=` falls back to the default.
"""
import os
from pathlib import Path


def resolve_project_path(value, default, root):
    """Return an absolute Path: `value` if given (relative to `root`), else `default`."""
    text = str(value).strip().strip('"').strip("'") if value is not None else ""
    path = Path(os.path.expandvars(os.path.expanduser(text))) if text else Path(default)
    if not path.is_absolute():
        path = Path(root) / path
    return path.resolve()


def path_from_env(name, default, root):
    return resolve_project_path(os.environ.get(name), default, root)
