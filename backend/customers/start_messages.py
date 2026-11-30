"""Read-only /start selection using checkout's existing eligibility service."""
import re
from django.core.exceptions import ValidationError
from core.ordering import START_MESSAGE, ordering_enabled

PARAMETERS = {'Ism', 'Qoldi', 'ChegirmaFoizi'}
TOKEN = re.compile(r'\[([^\[\]]+)\]')
SAFE_DEFAULT = 'Sizni yana ko‘rganimizdan xursandmiz, [Ism] aka!'

def validate_template(value):
    unknown = set(TOKEN.findall(value)) - PARAMETERS
    if unknown:
        raise ValidationError('Noma’lum parametr: ' + ', '.join(sorted(unknown)))
    if not value.strip():
        raise ValidationError('Xabar bo‘sh bo‘lmasligi kerak.')
    # Reserve space for substituted names and counts under Telegram's 4096 limit.
    if len(value) > 3000:
        raise ValidationError('Xabar 3000 belgidan oshmasin.')

def render_start_message(template, context):
    return TOKEN.sub(lambda m: str(context.get(m.group(1), '')), template)[:4096]

def message_context(customer, progress=None):
    name = (getattr(customer, 'full_name', '') or '').strip().split()
    progress = progress or {}
    return {'Ism': name[0][:100] if name else 'Hurmatli mijoz',
            'Qoldi': progress.get('available_count', 0),
            'ChegirmaFoizi': progress.get('percent', 3)}

def select_start_message(customer):
    from .ordering_models import MiniAppOrderingSettings, TelegramStartMessageRule
    if not ordering_enabled(customer):
        config = MiniAppOrderingSettings.objects.filter(pk=1).first()
        template = config.start_maintenance_message if config else START_MESSAGE
        return render_start_message(template or START_MESSAGE, message_context(customer)), False
    from .first_purchases import progress_for
    progress = progress_for(customer)
    context = message_context(customer, progress)
    conditions = {'first_purchase_remaining': lambda: bool(progress['is_active']) and progress['available_count'] > 0,
                  'default': lambda: True}
    for rule in TelegramStartMessageRule.objects.filter(is_active=True).order_by('priority', 'id'):
        matches = conditions.get(rule.condition_type)
        if matches and matches() and rule.message_template.strip():
            return render_start_message(rule.message_template, context), True
    return render_start_message(SAFE_DEFAULT, context), True
