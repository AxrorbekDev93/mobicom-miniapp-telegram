from zoneinfo import ZoneInfo
from django import forms
from django.utils import timezone
from .visibility import SELECTED, SCHEDULED


class AudienceFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields.get('public_at')
        if field:
            field.widget = forms.DateTimeInput(format='%Y-%m-%dT%H:%M',
                attrs={'type': 'datetime-local', 'class': 'vTextField', 'step': '60'})
            field.input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']
        self._audience_full_form = 'visibility_mode' in self.fields

    def clean(self):
        cleaned = super().clean()
        mode = cleaned.get('visibility_mode')
        if mode == SELECTED and not cleaned.get('visible_customers'):
            self.add_error('visible_customers', 'Kamida bitta mijozni tanlang yoki “Hammaga” rejimini belgilang.')
        if mode == SCHEDULED and not cleaned.get('public_at'):
            self.add_error('public_at', 'Hammaga ochilish sanasi va vaqtini kiriting.')
        return cleaned


class AudienceAdminMixin:
    @classmethod
    def audience_fields(cls):
        return ('visibility_mode', 'visible_customers', 'public_at', 'visibility_status')

    def visibility_status(self, obj):
        if not obj:
            return 'Saqlangandan keyin holati ko‘rinadi.'
        if not obj.is_active:
            return 'O‘chirilgan — hech kimga ko‘rinmaydi.'
        if obj.visibility_mode == 'public':
            return 'Hammaga ochiq.'
        if obj.visibility_mode == 'selected':
            return 'Faqat tanlangan mijozlarga ochiq.'
        if not obj.public_at:
            return 'Ochilish vaqti belgilanmagan.'
        if timezone.now() >= obj.public_at:
            return 'Belgilangan vaqt yetdi — hammaga ochiq.'
        value = timezone.localtime(obj.public_at, ZoneInfo('Asia/Tashkent')).strftime('%d.%m.%Y, %H:%M')
        return f'{value} dan hammaga ochiladi. Ungacha faqat tanlangan mijozlar ko‘radi.'

    visibility_status.short_description = 'Hozirgi ko‘rinish'
