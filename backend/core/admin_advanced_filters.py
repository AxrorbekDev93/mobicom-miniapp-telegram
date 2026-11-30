from copy import deepcopy
from django.core.exceptions import FieldError


class AdvancedAdminFilterMixin:
    change_list_template = "admin/advanced_change_list.html"
    advanced_filter_title = "Kengaytirilgan qidiruv"
    advanced_filter_fields = []

    def get_advanced_filter_fields(self, request):
        fields = deepcopy(self.advanced_filter_fields)

        for field in fields:
            current_value = request.GET.get(field["name"], "")
            field["current_value"] = current_value

            if field.get("type") in ("select", "bool"):
                for option in field.get("options", []):
                    option["selected"] = str(option.get("value", "")) == str(current_value)

        return fields

    def get_advanced_filter_context(self, request):
        return {
            "advanced_filter_title": self.advanced_filter_title,
            "advanced_filter_fields": self.get_advanced_filter_fields(request),
        }

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context.update(self.get_advanced_filter_context(request))
        return super().changelist_view(request, extra_context=extra_context)

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        for field in self.advanced_filter_fields:
            name = field["name"]
            value = request.GET.get(name, "")
            if value in ("", None):
                continue

            lookup = field.get("lookup", name)
            field_type = field.get("type", "text")

            try:
                if field_type == "bool":
                    if value == "1":
                        qs = qs.filter(**{lookup: True})
                    elif value == "0":
                        qs = qs.filter(**{lookup: False})

                elif field_type == "int":
                    value = str(value).strip()
                    if not value.isdigit():
                        return qs.none()
                    qs = qs.filter(**{lookup: int(value)})

                else:
                    qs = qs.filter(**{lookup: value})

            except (FieldError, ValueError, TypeError):
                return qs.none()

        return qs
