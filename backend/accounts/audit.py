from .models import AuditLog


def client_ip(request):
    if request is None:
        return None
    return request.META.get("REMOTE_ADDR")


def audit(request, action, summary, obj=None, user=None, **details):
    """Write one audit entry inside the caller's transaction."""
    actor = user if user is not None else (getattr(request, "user", None) if request else None)
    if actor is not None and not actor.is_authenticated:
        actor = None
    return AuditLog.objects.create(
        actor=actor,
        actor_role=getattr(actor, "role", "") or "",
        action=action,
        object_type=obj.__class__.__name__ if obj is not None else "",
        object_id=str(getattr(obj, "pk", "") or ""),
        summary=summary[:255],
        details=details,
        ip_address=client_ip(request),
    )
