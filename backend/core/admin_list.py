"""Shared pieces for the redesigned admin change lists (orders, customers, ...).

- ListPagerMixin: puts `list_pager` into the change-list context; the pager is rendered
  right under the table by templates/admin/includes/mobi_pager.html (include it from the
  ModelAdmin's list_after_template) and the sticky footer pager is dropped by a
  per-model change_list.html that empties {% block pagination %}.
- time_ago(): short Uzbek "… oldin" label.
- Uzbek-titled versions of Django's built-in list filters.
"""
from django.contrib import admin
from django.utils import timezone


def time_ago(value):
    seconds = int((timezone.now() - value).total_seconds())
    if seconds < 60:
        return "hozirgina"
    if seconds < 3600:
        return f"{seconds // 60} daqiqa oldin"
    if seconds < 86400:
        return f"{seconds // 3600} soat oldin"
    days = seconds // 86400
    return "kecha" if days == 1 else f"{days} kun oldin"


def titled_filter(base, title):
    """Return a subclass of a built-in field list filter with an Uzbek title."""
    class _Titled(base):
        def __init__(self, field, request, params, model, model_admin, field_path):
            super().__init__(field, request, params, model, model_admin, field_path)
            self.title = title
    _Titled.__name__ = f"{base.__name__}_{title}"
    return _Titled


class UzDateFieldListFilter(admin.DateFieldListFilter):
    LABELS = {"Any date": "Istalgan sana", "Today": "Bugun", "Past 7 days": "So‘nggi 7 kun",
              "This month": "Shu oy", "This year": "Shu yil", "No date": "Sanasiz", "Has date": "Sanali"}

    def __init__(self, field, request, params, model, model_admin, field_path):
        super().__init__(field, request, params, model, model_admin, field_path)
        self.title = "sana"
        self.links = tuple((self.LABELS.get(str(t), t), q) for t, q in self.links)


class ListPagerMixin:
    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        ctx = getattr(response, "context_data", None)
        if ctx and "cl" in ctx:
            try:
                ctx["list_pager"] = self._list_pager(ctx["cl"])
            except Exception:  # the pager must never break the list itself
                pass
        return response

    @staticmethod
    def _list_pager(cl):
        from django.contrib.admin.views.main import ALL_VAR, PAGE_VAR
        paginator, page, total = cl.paginator, cl.page_num, cl.result_count
        if cl.show_all and cl.can_show_all:
            first, last, pages = (1 if total else 0), total, []
        else:
            first = (page - 1) * cl.list_per_page + 1 if total else 0
            last = min(page * cl.list_per_page, total)
            pages = [{"gap": True} if n == paginator.ELLIPSIS else
                     {"num": n, "url": cl.get_query_string({PAGE_VAR: n}, [ALL_VAR]), "on": n == page}
                     for n in paginator.get_elided_page_range(page, on_each_side=1, on_ends=1)]
        multi = paginator.num_pages > 1 and not cl.show_all
        return {
            "first": first, "last": last, "total": total, "pages": pages if multi else [],
            "noun": getattr(cl.model_admin, "pager_noun", "ta yozuv"),
            "prev": cl.get_query_string({PAGE_VAR: page - 1}, [ALL_VAR]) if multi and page > 1 else "",
            "next": cl.get_query_string({PAGE_VAR: page + 1}, [ALL_VAR]) if multi and page < paginator.num_pages else "",
            "show_all": cl.get_query_string({ALL_VAR: ""}, [PAGE_VAR]) if multi and cl.can_show_all else "",
            "paged": cl.get_query_string(remove=[ALL_VAR]) if cl.show_all and paginator.num_pages > 1 else "",
        }
