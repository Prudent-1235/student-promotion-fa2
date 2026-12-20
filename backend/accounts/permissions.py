"""Backend role-based access control. Templates hide links, but every view checks again here."""
from functools import wraps

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import Http404

from .models import Role


def role_required(*roles):
    allowed = {r.value if hasattr(r, "value") else r for r in roles}

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated or not user.is_active or user.role not in allowed:
                raise PermissionDenied("Your role cannot perform this action.")
            return view(request, *args, **kwargs)
        wrapper.allowed_roles = allowed
        return wrapper
    return decorator


def demo_tools_required(view):
    """The page exists only when SHOW_DEMO_TOOLS is true in .env; otherwise it answers 404."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not settings.SHOW_DEMO_TOOLS:
            raise Http404("This page is turned off.")
        return view(request, *args, **kwargs)
    return wrapper


ADMIN = Role.ADMIN
REGISTRAR = Role.REGISTRAR
HOD = Role.HOD
LECTURER = Role.LECTURER
STUDENT = Role.STUDENT
