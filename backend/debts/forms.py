from django import forms

from .models import DebtImportBatch


class DebtImportUploadForm(forms.ModelForm):
    class Meta:
        model = DebtImportBatch
        fields = ["import_type", "file"]

    def clean_file(self):
        f = self.cleaned_data["file"]
        name = f.name.lower()

        if not (name.endswith(".xlsx") or name.endswith(".xls")):
            raise forms.ValidationError("Faqat Excel fayl (.xlsx yoki .xls) yuklash mumkin.")

        return f
