from django import template
from django.utils.html import format_html

register = template.Library()

STATUS_TONES = {
    "DRAFT": "secondary", "SUBMITTED": "info", "RETURNED": "warning", "FORWARDED": "success",
    "PENDING": "info", "CONFIRMED": "primary", "APPROVED": "success", "STALE": "warning", "NOT_SCORED": "danger",
    "PROMOTED": "success", "REPEAT": "danger", "REVIEW": "warning",
    "ADMIN": "dark", "REGISTRAR": "primary", "HOD": "info", "LECTURER": "purple", "STUDENT": "success",
}


@register.simple_tag(takes_context=True)
def qs(context, **changes):
    """Current query string with some parameters changed (keeps search, filters and sort)."""
    params = context["request"].GET.copy()
    for k, v in changes.items():
        if v in (None, ""):
            params.pop(k, None)
        else:
            params[k] = v
    return "?" + params.urlencode() if params else "?"


@register.simple_tag(takes_context=True)
def sort_th(context, key, label):
    request = context["request"]
    current = request.GET.get("sort") or context.get("default_sort", "")
    params = request.GET.copy()
    params.pop("page", None)
    if current == key:
        params["sort"], icon = "-" + key, "bi-sort-up"
    elif current == "-" + key:
        params["sort"], icon = key, "bi-sort-down"
    else:
        params["sort"], icon = key, "bi-arrow-down-up text-muted opacity-50"
    return format_html('<th scope="col"><a class="sort-link" href="?{}">{} <i class="bi {}"></i></a></th>',
                       params.urlencode(), label, icon)


@register.filter
def badge(value, label=None):
    tone = STATUS_TONES.get(str(value), "secondary")
    return format_html('<span class="badge rounded-pill text-bg-{}">{}</span>', tone, label or value)


@register.filter
def modname(module, extra=""):
    """A module as CODE (Title): the text wraps, and hovering shows the full name."""
    if module is None:
        return "—"
    code, title = getattr(module, "code", ""), getattr(module, "title", "")
    full = f"{code} ({title})" if title else code
    return format_html('<span class="mod-name" title="{}"><span class="mod-code">{}</span>'
                       '{}</span>', full, code,
                       format_html(' <span class="mod-title">({})</span>', title) if title else "")


@register.filter
def pct(value):
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return "—"


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


_WORDS = {"avg": "average", "semester1": "semester 1", "semester2": "semester 2"}


@register.filter
def field_label(name):
    """Turns a feature name like semester1_avg into 'Semester 1 average'."""
    words = [_WORDS.get(w, w) for w in str(name).split("_")]
    text = " ".join(words)
    return text[:1].upper() + text[1:]


def confidence_band(score):
    """(label, tone) for a top class score, using the bands in ACADEMIC_SETTINGS."""
    from django.conf import settings
    acad = settings.ACADEMIC_SETTINGS
    try:
        score = float(score)
    except (TypeError, ValueError):
        return None, None
    if score >= acad["HIGH_CONFIDENCE_THRESHOLD"]:
        return "High", "success"
    if score >= acad["LOW_CONFIDENCE_THRESHOLD"]:
        return "Medium", "warning"
    return "Low", "danger"


@register.filter
def confidence(score):
    """Compact confidence pill: percentage, band and a small bar."""
    label, tone = confidence_band(score)
    if label is None:
        return "—"
    value = f"{float(score) * 100:.0f}"
    return format_html(
        '<span class="conf conf-{}" title="Confidence {}: the model gave its recommendation a score of {}%">'
        '<span class="conf-pct">{}%</span><span class="conf-bar"><span style="width:{}%"></span></span>'
        '<span class="conf-label">{}</span></span>', tone, label.lower(), value, value, value, label)


@register.filter
def confidence_label(score):
    return confidence_band(score)[0] or ""


@register.filter
def confidence_tone(score):
    return confidence_band(score)[1] or "secondary"
