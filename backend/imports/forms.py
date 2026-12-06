from django import forms


class ProductExcelImportForm(forms.Form):
    file = forms.FileField(label="Products Excel file (.xlsx)")


class PriceExcelImportForm(forms.Form):
    file = forms.FileField(label="Prices Excel file (.xlsx)")


class StockExcelImportForm(forms.Form):
    file = forms.FileField(label="Stocks Excel file (.xlsx)")


class PersonalSaleExcelImportForm(forms.Form):
    file = forms.FileField(label="Personal Sale Excel file (.xlsx)")


class GlobalSaleExcelImportForm(forms.Form):
    file = forms.FileField(label="Global Sale Excel file (.xlsx)")

class OutletProductExcelImportForm(forms.Form):
    file = forms.FileField(label="Outlet Excel file")

