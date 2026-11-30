"""Durable opt-in queue. Starting a worker never queues or resumes old campaigns."""
from contextlib import contextmanager
from datetime import timedelta
from django.db import connection,transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import BroadcastMessage,BroadcastLog
from .audience import select_pending_customers

@contextmanager
def delivery_lock(pk):
    if connection.vendor!='postgresql':
        yield True;return
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_try_advisory_lock(%s,%s)',[48291,int(pk)]);held=cursor.fetchone()[0]
    try:yield held
    finally:
        if held:
            with connection.cursor() as cursor:cursor.execute('SELECT pg_advisory_unlock(%s,%s)',[48291,int(pk)])

def enqueue(pk,retry=False):
    with transaction.atomic():
        obj=BroadcastMessage.objects.select_for_update().get(pk=pk)
        if obj.status=='queued':raise ValidationError('Bu xabar allaqachon navbatda.')
        if obj.status=='sent' and not retry:raise ValidationError('Yakunlangan xabar uchun davom ettirishni tanlang.')
        with delivery_lock(obj.pk) as held:
            if not held:raise ValidationError('Bu xabar hozir yuborilmoqda.')
            if obj.status=='sending':
                last=BroadcastLog.objects.filter(broadcast=obj).order_by('-sent_at').values_list('sent_at',flat=True).first()
                if last and last>timezone.now()-timedelta(minutes=10):raise ValidationError('Yuborish hali faol bo‘lishi mumkin. Biroz kuting.')
            if not select_pending_customers(obj).exists():raise ValidationError('Yuborish uchun mos mijoz qolmagan. Auditoriyani tekshiring.')
            obj.status='queued';obj.sent_at=None;obj.save(update_fields=['status','sent_at'])
        return obj
