"""Explicit local calendar slots, shared by the admin and server scheduler."""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from django import forms
from django.core.exceptions import ValidationError

TASHKENT = ZoneInfo('Asia/Tashkent')
MAX_SLOTS = 500


def normalize_slots(value):
    if not isinstance(value, list) or len(value) > MAX_SLOTS:
        raise ValidationError('Jadval ro‘yxat bo‘lishi va 500 tadan oshmasligi kerak.')
    slots = set()
    for item in value:
        if not isinstance(item, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', item):
            raise ValidationError('Sana va vaqt noto‘g‘ri. Sana hamda vaqtni qayta tanlang.')
        try:
            parsed = datetime.strptime(item, '%Y-%m-%dT%H:%M')
        except ValueError:
            raise ValidationError('Sana yoki vaqt mavjud emas.') from None
        if parsed.year < 2026 or parsed.year > 2100:
            raise ValidationError('2026–2100 oralig‘idagi sanani tanlang.')
        slots.add(item)
    return sorted(slots)


def slot_datetime(slot):
    return datetime.strptime(slot, '%Y-%m-%dT%H:%M').replace(tzinfo=TASHKENT)


class ScheduleSlotsWidget(forms.Widget):
    template_name = 'admin/channel_posting/schedule_slots.html'

    def render(self, name, value, attrs=None, renderer=None):
        from django.template.loader import render_to_string
        from django.utils.safestring import mark_safe
        return mark_safe(render_to_string(self.template_name, self.get_context(name, value, attrs)))

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                value = []
        context['widget']['value'] = json.dumps(value or [])
        context['widget']['statuses'] = json.dumps(getattr(self, 'statuses', {}), ensure_ascii=False)
        return context

    class Media:
        css = {'all': ('admin/post-schedule-v1.css',)}
        js = ('admin/post-schedule-v1.js',)


class PostingRuleForm(forms.ModelForm):
    scheduled_slots = forms.JSONField(required=False, label='Yuborish jadvali', widget=ScheduleSlotsWidget)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['scheduled_slots'].widget.statuses = {
                row.scheduled_at.astimezone(TASHKENT).strftime('%Y-%m-%dT%H:%M'): row.get_status_display()
                for row in self.instance.scheduled_runs.all()
            }

    def clean_scheduled_slots(self):
        return normalize_slots(self.cleaned_data.get('scheduled_slots') or [])

    def clean(self):
        data = super().clean()
        mode = data.get('schedule_type')
        if mode == 'dated_times':
            if not data.get('scheduled_slots'):
                self.add_error('scheduled_slots', 'Kamida bitta sana va vaqtni jadvalga qo‘shing.')
            # These album types use a separately curated daily product plan.
            from .day_product import ALBUM_SOURCES
            if data.get('source_type') in ALBUM_SOURCES:
                self.add_error('schedule_type', 'Bu albom turi kuniga bir marta yuboriladi. Bir nechta vaqt uchun Aksiya yoki kategoriya postini tanlang.')
        elif mode in ('daily', 'selected_days') and not data.get('schedule_time'):
            self.add_error('schedule_time', 'Post vaqtini belgilang.')
        return data
