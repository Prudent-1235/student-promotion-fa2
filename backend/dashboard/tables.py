"""Server-side search, filter, sort and pagination for every table (works without JavaScript)."""
from django.core.paginator import Paginator
from django.db.models import Q


def table(request, qs, search=(), sorts=None, default_sort=None, filters=None, per_page=15):
    sorts = sorts or {}
    q = request.GET.get("q", "").strip()
    if q and search:
        cond = Q()
        for field in search:
            cond |= Q(**{f"{field}__icontains": q})
        qs = qs.filter(cond)
    active_filters = {}
    for param, field in (filters or {}).items():
        value = request.GET.get(param, "").strip()
        if value:
            qs = qs.filter(**{field: value})
            active_filters[param] = value
    sort = request.GET.get("sort") or default_sort or ""
    key = sort.lstrip("-")
    if key in sorts:
        qs = qs.order_by(("-" if sort.startswith("-") else "") + sorts[key], "pk")
    page = Paginator(qs, per_page).get_page(request.GET.get("page"))
    return {"page": page, "q": q, "sort": sort, "filters": active_filters, "total": page.paginator.count}
