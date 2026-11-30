from django import forms


class NewArrivalImportForm(forms.Form):
    excel_file = forms.FileField(label="Excel fayl (.xlsx)")
