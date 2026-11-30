from django import forms

from .models import Customer
from stores.models import Store


class CustomerAdminForm(forms.ModelForm):
    store_select = forms.ModelChoiceField(
        queryset=Store.objects.filter(is_active=True).order_by("store_name"),
        required=False,
        label="Biriktirilgan do‘kon"
    )

    class Meta:
        model = Customer
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        store_code = ""
        if getattr(self.instance, "pk", None):
            store_code = getattr(self.instance, "store_code", "") or ""

        if not store_code:
            store_code = self.initial.get("store_code", "") or ""

        store = None
        if store_code:
            store = Store.objects.filter(store_code=str(store_code)).first()

        if "store_select" in self.fields:
            self.fields["store_select"].initial = store

        if "store_name" in self.fields:
            self.fields["store_name"].required = False

        if "store_code" in self.fields:
            self.fields["store_code"].required = False

        # Admin custom template JS ba'zi fieldlarni POSTda bo'sh yuborib qo'yyapti.
        # Edit rejimida required validation formani to'xtatmasligi uchun muhim fieldlarni optional qilamiz.
        if getattr(self.instance, "pk", None):
            for field in [
                "full_name",
                "phone",
                "sap_id",
                "sap_name",
                "smartup_id",
                "smartup_name",
                "telegram_id",
                "status",
                "region",
                "price_type",
                "personal_discount_percent",
                "store_name",
                "store_code",
            ]:
                if field in self.fields:
                    self.fields[field].required = False

    def clean(self):
        cleaned_data = super().clean()

        # Agar edit paytida POSTda muhim field bo'sh kelsa,
        # eski qiymatni qayta qo'yamiz. Shunda ma'lumotlar o'chib ketmaydi.
        if getattr(self.instance, "pk", None):
            old_customer = Customer.objects.filter(pk=self.instance.pk).first()
            if old_customer:
                preserve_fields = [
                    "full_name",
                    "phone",
                    "sap_id",
                    "telegram_id",
                    "status",
                    "region",
                    "price_type",
                    "personal_discount_percent",
                    "store_name",
                    "store_code",
                ]

                for field in preserve_fields:
                    posted_value = self.data.get(field, None)
                    old_value = getattr(old_customer, field, None)

                    if posted_value is not None and str(posted_value).strip() == "" and old_value not in (None, ""):
                        cleaned_data[field] = old_value
                        setattr(self.instance, field, old_value)

        return cleaned_data

    def save(self, commit=True):
        # FINAL SAFETY:
        # Custom admin template fieldlarni ko'chirgani sababli POSTda ayrim maydonlar kelmayapti.
        # Save qilishdan oldin bo'sh/None bo'lgan muhim fieldlarni DBdagi eski qiymat bilan tiklaymiz.
        if getattr(self.instance, "pk", None):
            old_customer = Customer.objects.filter(pk=self.instance.pk).first()
            if old_customer:
                preserve_fields = [
                    "telegram_id",
                    "full_name",
                    "phone",
                    "sap_id",
                    "sap_name",
                    "smartup_id",
                    "smartup_name",
                    "status",
                    "region",
                    "price_type",
                    "personal_discount_percent",
                    "store_name",
                    "store_code",
                ]

                for field in preserve_fields:
                    old_value = getattr(old_customer, field, None)
                    new_value = getattr(self.instance, field, None)

                    if new_value is None or str(new_value).strip() == "":
                        setattr(self.instance, field, old_value)
                        if field in self.cleaned_data:
                            self.cleaned_data[field] = old_value

        store = self.cleaned_data.get("store_select")

        if store:
            self.instance.store_name = store.store_name
            self.instance.store_code = str(store.store_code)
            # Narx region qo'lda tanlanadi; store tanlanganda ustidan bosilmaydi.
            if not getattr(self.instance, "region", None) and hasattr(store, "region") and store.region:
                self.instance.region = store.region

        instance = super().save(commit=commit)
        return instance

