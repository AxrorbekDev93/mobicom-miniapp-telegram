"""Admin screens for managing Web katalog employees.

These employees authenticate only to the public catalogue.  They are ordinary
Django users and deliberately do not receive staff/admin permissions.
"""
from django import forms
from django.contrib import admin, messages
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.views.decorators.http import require_http_methods

from .models import Store, StoreUserAccess


class CatalogEmployeeForm(forms.Form):
    username = forms.CharField(label="Login", max_length=150, widget=forms.TextInput(attrs={"autocomplete": "username"}))
    first_name = forms.CharField(label="Ism", max_length=150, required=False)
    last_name = forms.CharField(label="Familiya", max_length=150, required=False)
    is_active = forms.BooleanField(label="Kirish faol", required=False, initial=True)
    stores = forms.ModelMultipleChoiceField(
        label="Ko‘ra oladigan do‘konlar / viloyatlar",
        queryset=Store.objects.none(),
        widget=forms.CheckboxSelectMultiple,
        help_text="Kamida bitta do‘konni tanlang. Narx va qoldiq aynan tanlangan do‘kon bo‘yicha chiqadi.",
    )
    password1 = forms.CharField(label="Parol", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Parolni tasdiqlang", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["stores"].queryset = Store.objects.filter(is_active=True).order_by("store_code")
        if user is not None and not self.is_bound:
            self.initial.update({
                "username": user.username,
                "first_name": user.first_name,
                "last_name": user.last_name,
                "is_active": user.is_active,
                "stores": Store.objects.filter(user_accesses__user=user, user_accesses__is_active=True),
            })

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        users = User.objects.filter(username=username)
        if self.user is not None:
            users = users.exclude(pk=self.user.pk)
        if users.exists():
            raise forms.ValidationError("Bu login allaqachon ishlatilmoqda.")
        return username

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if self.user is None and not password1:
            self.add_error("password1", "Parolni kiriting.")
        if password1 or password2:
            if password1 != password2:
                self.add_error("password2", "Parollar bir xil emas.")
            elif password1:
                try:
                    validate_password(password1, self.user)
                except ValidationError as error:
                    self.add_error("password1", error)
        return cleaned

    @staticmethod
    def _replace_store_accesses(user, stores):
        selected_ids = {store.pk for store in stores}
        current = {access.store_id: access for access in StoreUserAccess.objects.filter(user=user)}
        for store_id, access in current.items():
            if store_id not in selected_ids:
                access.delete()
        for store in stores:
            access = current.get(store.pk)
            if access is None:
                StoreUserAccess.objects.create(user=user, store=store, is_active=True)
            elif not access.is_active:
                access.is_active = True
                access.save(update_fields=["is_active"])

    def save(self):
        with transaction.atomic():
            user = self.user or User()
            user.username = self.cleaned_data["username"]
            user.first_name = self.cleaned_data["first_name"]
            user.last_name = self.cleaned_data["last_name"]
            user.is_active = self.cleaned_data["is_active"]
            # Catalogue accounts must never acquire back-office access here.
            if self.user is None:
                user.is_staff = False
                user.is_superuser = False
            if self.cleaned_data.get("password1"):
                user.set_password(self.cleaned_data["password1"])
            user.save()
            self._replace_store_accesses(user, self.cleaned_data["stores"])
        return user


class CatalogEmployeeUpdateForm(CatalogEmployeeForm):
    password1 = forms.CharField(
        label="Yangi parol", required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Parolni o‘zgartirmaslik uchun bo‘sh qoldiring.",
    )
    password2 = forms.CharField(
        label="Yangi parolni tasdiqlang", required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )


def _ensure_catalog_admin(request):
    if not request.user.has_perm("auth.add_user"):
        raise PermissionDenied


def _employees(query=""):
    access_query = StoreUserAccess.objects.select_related("store").order_by("store__store_code")
    result = User.objects.filter(store_accesses__isnull=False).distinct().prefetch_related(
        Prefetch("store_accesses", queryset=access_query, to_attr="catalog_store_accesses")
    ).order_by("username")
    if query:
        result = result.filter(username__icontains=query)
    return result


@require_http_methods(["GET"])
def employee_list(request):
    _ensure_catalog_admin(request)
    query = request.GET.get("q", "").strip()
    context = {
        **admin.site.each_context(request),
        "title": "Web katalog xodimlari",
        "employees": _employees(query),
        "query": query,
    }
    return TemplateResponse(request, "admin/web_catalog/employees.html", context)


@require_http_methods(["GET", "POST"])
def employee_create(request):
    _ensure_catalog_admin(request)
    form = CatalogEmployeeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"{user.username} uchun Web katalog hisobi yaratildi.")
        return redirect("web_catalog_employee_list")
    context = {
        **admin.site.each_context(request),
        "title": "Web katalog xodimi qo‘shish",
        "form": form,
        "is_new": True,
    }
    return TemplateResponse(request, "admin/web_catalog/employee_form.html", context)


@require_http_methods(["GET", "POST"])
def employee_change(request, user_id):
    _ensure_catalog_admin(request)
    # A catalogue employee may have access to several stores.  A join through
    # those rows duplicates the user, so use a distinct queryset rather than
    # ``get()`` on the join.
    user = User.objects.filter(pk=user_id, store_accesses__isnull=False).distinct().first()
    if user is None:
        raise Http404
    form = CatalogEmployeeUpdateForm(request.POST or None, user=user)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"{user.username} xodimining Web katalog ruxsatlari saqlandi.")
        return redirect("web_catalog_employee_list")
    context = {
        **admin.site.each_context(request),
        "title": f"{user.username} — Web katalog ruxsatlari",
        "form": form,
        "employee": user,
        "is_new": False,
    }
    return TemplateResponse(request, "admin/web_catalog/employee_form.html", context)


urlpatterns = [
    path("", admin.site.admin_view(employee_list), name="web_catalog_employee_list"),
    path("employees/add/", admin.site.admin_view(employee_create), name="web_catalog_employee_add"),
    path("employees/<int:user_id>/", admin.site.admin_view(employee_change), name="web_catalog_employee_change"),
]
