"""Durable once-per-slot claims. No new cron or automatic send retries."""
from contextlib import contextmanager
from django.db import connection
from django.utils import timezone
from .models import PostingRule, ScheduledPostingRun
from .schedule_fields import normalize_slots, slot_datetime


@contextmanager
def rule_lock(rule_id):
    locked = True
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_try_advisory_lock(%s, %s)', [73402820, rule_id])
            locked = cursor.fetchone()[0]
    try:
        yield locked
    finally:
        if locked and connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_unlock(%s, %s)', [73402820, rule_id])


def run_dated_rule(rule, now=None):
    from .services import send_rule_now
    now = now or timezone.now()
    completed = []
    with rule_lock(rule.pk) as locked:
        if not locked:
            return completed
        # Re-read after locking so an admin's cancellation takes effect.
        rule = PostingRule.objects.get(pk=rule.pk)
        if not rule.is_active or rule.schedule_type != 'dated_times':
            return completed
        for slot in normalize_slots(rule.scheduled_slots):
            scheduled_at = slot_datetime(slot)
            delay = (now - scheduled_at).total_seconds()
            if delay < 0:
                continue
            missed = delay > 119
            run, created = ScheduledPostingRun.objects.get_or_create(
                rule=rule, scheduled_at=scheduled_at,
                defaults={'status': 'missed' if missed else 'running',
                          'finished_at': now if missed else None},
            )
            if not created or missed:
                continue
            # The claim is committed before Telegram. Interrupted/ambiguous sends
            # stay claimed, so the next cron tick cannot duplicate a channel post.
            try:
                results = send_rule_now(rule)
                run.results = results
                statuses = [item.get('status') for item in results]
                run.status = ('failed' if 'failed' in statuses else
                              'sent' if statuses and all(s == 'sent' for s in statuses) else 'skipped')
                if not statuses:
                    run.error = 'Yuborishga ruxsat berilgan kanal tanlanmagan.'
            except Exception as exc:
                run.status = 'failed'
                run.error = f'Yuborish yakunlanmadi ({type(exc).__name__}). Post tarixini tekshiring.'
            run.finished_at = timezone.now()
            run.save(update_fields=['status', 'results', 'error', 'finished_at'])
            completed.append(run)
    return completed
