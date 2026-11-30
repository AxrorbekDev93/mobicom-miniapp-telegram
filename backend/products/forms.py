from django import forms


class BulkProductImageImportForm(forms.Form):
    zip_file = forms.FileField(label="ZIP fayl")
    replace_existing = forms.BooleanField(
        required=False,
        initial=True,
        label="Mavjud rasmlarni almashtirish"
    )
