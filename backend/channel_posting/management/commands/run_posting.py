from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from channel_posting.models import PostingRule
from channel_posting.services import send_rule_now


WEEKDAY_FIELD_MAP = {
    0: "run_on_monday",
    1: "run_on_tuesday",
    2: "run_on_wednesday",
    3: "run_on_thursday",
    4: "run_on_friday",
    5: "run_on_saturday",
    6: "run_on_sunday",
}

MANUAL_VALUES = {
    "manual",
    "faqat qo'lda",
    "faqat qo‘lda",
}

DAILY_VALUES = {
    "daily",
    "har kuni",
}

SELECTED_VALUES = {
    "selected_days",
    "belgilangan kunlarda",
}


def _matches_today(rule, now_local):
    schedule_type = str(getattr(rule, "schedule_type", "") or "").strip().lower()
    today_field = WEEKDAY_FIELD_MAP[now_local.weekday()]

    if schedule_type in MANUAL_VALUES:
        return False

    if schedule_type in DAILY_VALUES:
        return True

    if schedule_type in SELECTED_VALUES:
        return bool(getattr(rule, today_field, False))

    # Fallback:
    # agar hafta flaglaridan bittasi yoqilgan bo‘lsa — bugungisini tekshir
    weekday_flags = [bool(getattr(rule, f, False)) for f in WEEKDAY_FIELD_MAP.values()]
    if any(weekday_flags):
        return bool(getattr(rule, today_field, False))

    # hech nima belgilanmagan bo‘lsa — daily deb qabul qilamiz
    return True


def _should_run_now(rule, now_local):
    rule_time = getattr(rule, "schedule_time", None)
    if not rule_time:
        return False

    scheduled_dt = now_local.replace(
        hour=rule_time.hour,
        minute=rule_time.minute,
        second=0,
        microsecond=0,
    )

    # Faqat scheduled vaqt o‘tgandan keyin, 2 daqiqa ichida
    delta = (now_local - scheduled_dt).total_seconds()
    return 0 <= delta <= 119


def _stamp_path(rule, now_local):
    key = f"{rule.pk}_{now_local.strftime('%Y%m%d_%H%M')}"
    return Path("/tmp") / f"mobicom_posting_{key}.stamp"


class Command(BaseCommand):
    help = "Run scheduled channel postings safely"

    def handle(self, *args, **options):
        now_local = timezone.localtime()
        ran = 0
        from channel_posting.planning import ensure_weekly_plans
        ensure_weekly_plans()

        rules = PostingRule.objects.filter(is_active=True).prefetch_related("channels")

        from channel_posting.day_product import ALBUM_SOURCES, send_day_product

        for rule in rules:
            if rule.schedule_type == "dated_times":
                from channel_posting.dated_schedule import run_dated_rule
                try:
                    runs = run_dated_rule(rule, now=now_local)
                    for run in runs:
                        self.stdout.write(f"rule={rule.pk} slot={run.scheduled_at.isoformat()} status={run.status}")
                    ran += len(runs)
                except Exception as exc:
                    self.stderr.write(f"FAIL rule={rule.pk}: {type(exc).__name__}")
                continue

            if not _matches_today(rule, now_local):
                continue

            if not _should_run_now(rule, now_local):
                continue

            if rule.source_type in ALBUM_SOURCES:
                scheduled_at = now_local.replace(hour=rule.schedule_time.hour, minute=rule.schedule_time.minute, second=0, microsecond=0)
                try:
                    results = send_day_product(rule, scheduled_at=scheduled_at)
                    for result in results:
                        self.stdout.write(f"rule={rule.pk} {result['channel']}: {result['status']} {result['error']}")
                    ran += bool(results)
                except Exception as e:
                    self.stderr.write(f"FAIL rule={rule.pk}: {type(e).__name__}")
                continue

            stamp = _stamp_path(rule, now_local)
            if stamp.exists():
                continue

            try:
                send_rule_now(rule)
                stamp.write_text(now_local.isoformat(), encoding="utf-8")
                ran += 1
                self.stdout.write(self.style.SUCCESS(f"OK rule={rule.pk} name={rule.name}"))
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"FAIL rule={rule.pk} name={rule.name}: {e}"))

        self.stdout.write(f"Done. Ran {ran} rule(s).")
