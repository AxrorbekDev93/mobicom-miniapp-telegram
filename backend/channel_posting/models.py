from django.db import models
from django.utils import timezone


SOURCE_TYPE_CHOICES = [
    ("day_product", "Kun mahsuloti"),
    ("outlet_album", "Outlet (albom)"),
    ("new_product_album", "Yangilik mahsulotlar (albom)"),
    ("stock_rotation", "Umumiy astatka"),
    ("category_rotation", "Kategoriya bo‘yicha"),
    ("new_arrivals", "Yangi kelganlar"),
    ("promotion", "Aksiya"),
    ("brand_rotation", "Brend bo‘yicha"),
    ("global_sale_rotation", "Global aksiya"),
]

SCHEDULE_TYPE_CHOICES = [
    ("manual", "Faqat qo‘lda"),
    ("daily", "Har kuni"),
    ("selected_days", "Belgilangan kunlarda"),
    ("dated_times", "Sana va bir nechta vaqt"),
]

SORT_MODE_CHOICES = [
    ("oldest_first", "Eskiroq mahsulotlar oldin"),
    ("newest_first", "Yangi mahsulotlar oldin"),
    ("stock_high_to_low", "Stock ko‘pdan kamga"),
    ("stock_low_to_high", "Stock kamdan ko‘pga"),
    ("sap_id_asc", "SAP ID bo‘yicha"),
]

STATUS_CHOICES = [
    ("draft", "Draft"),
    ("sent", "Yuborildi"),
    ("failed", "Xato"),
    ("skipped", "O‘tkazib yuborildi"),
]


class TelegramChannel(models.Model):
    name = models.CharField("Kanal nomi", max_length=255)
    region_code = models.CharField("Viloyat / do‘kon kodi", max_length=100, blank=True)
    store = models.ForeignKey("stores.Store", verbose_name="Bog‘langan do‘kon", on_delete=models.SET_NULL, null=True, blank=True, related_name="telegram_channels")
    chat_id = models.CharField("Telegram chat ID", max_length=255, unique=True)
    is_active = models.BooleanField
    allow_posting = models.BooleanField("Post qilishga ruxsat", default=True)
    min_stock_threshold = models.PositiveIntegerField("Minimal stock", default=1)
    cooldown_hours = models.PositiveIntegerField("Qayta post oralig‘i (soat)", default=72)
    notes = models.TextField("Izoh", blank=True)
    created_at = models.DateTimeField("Yaratilgan vaqt", auto_now_add=True)
    updated_at = models.DateTimeField("Yangilangan vaqt", auto_now=True)

    class Meta:
        verbose_name = "Telegram kanal"
        verbose_name_plural = "Telegram kanallar"
        ordering = ["name"]

    def __str__(self):
        return self.name


class PostingRule(models.Model):
    name = models.CharField("Qoida nomi", max_length=255)
    is_active = models.BooleanField("Aktiv", default=True)

    channels = models.ManyToManyField(
        TelegramChannel,
        verbose_name="Kanallar",
        related_name="posting_rules",
        blank=True,
    )

    source_type = models.CharField(
        "Post manbasi",
        max_length=50,
        choices=SOURCE_TYPE_CHOICES,
        default="stock_rotation",
    )
    fallback_source_type = models.CharField(
        "Agar topilmasa o‘rniga",
        max_length=50,
        choices=SOURCE_TYPE_CHOICES,
        blank=True,
        default="",
    )

    category = models.ForeignKey(
        "products.Category",
        verbose_name="Kategoriya",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    brand_name = models.CharField("Brend nomi", max_length=255, blank=True)

    post_count = models.PositiveIntegerField("Bitta postdagi mahsulot soni", default=6)
    sort_mode = models.CharField(
        "Tartiblash usuli",
        max_length=50,
        choices=SORT_MODE_CHOICES,
        default="sap_id_asc",
    )

    schedule_type = models.CharField(
        "Ishlash turi",
        max_length=30,
        choices=SCHEDULE_TYPE_CHOICES,
        default="manual",
    )
    schedule_time = models.TimeField("Post vaqti", null=True, blank=True)
    scheduled_slots = models.JSONField("Yuborish jadvali", default=list, blank=True)

    run_on_monday = models.BooleanField("Dushanba", default=True)
    run_on_tuesday = models.BooleanField("Seshanba", default=True)
    run_on_wednesday = models.BooleanField("Chorshanba", default=True)
    run_on_thursday = models.BooleanField("Payshanba", default=True)
    run_on_friday = models.BooleanField("Juma", default=True)
    run_on_saturday = models.BooleanField("Shanba", default=True)
    run_on_sunday = models.BooleanField("Yakshanba", default=True)

    allow_repeat_after_cycle = models.BooleanField("Aylanish tugagach qayta boshlasin", default=True)
    notes = models.TextField("Izoh", blank=True)

    created_at = models.DateTimeField("Yaratilgan vaqt", auto_now_add=True)
    updated_at = models.DateTimeField("Yangilangan vaqt", auto_now=True)

    class Meta:
        verbose_name = "Post qoidasi"
        verbose_name_plural = "Post qoidalari"
        ordering = ["name"]

    def __str__(self):
        return self.name


class ScheduledPostingRun(models.Model):
    rule = models.ForeignKey(PostingRule, on_delete=models.CASCADE, related_name="scheduled_runs")
    scheduled_at = models.DateTimeField("Belgilangan vaqt")
    status = models.CharField("Holat", max_length=16, choices=[
        ("running", "Yuborilmoqda"), ("sent", "Yuborildi"),
        ("failed", "Xato"), ("skipped", "O‘tkazib yuborildi"),
        ("missed", "Vaqti o‘tgan"),
    ])
    results = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["rule", "scheduled_at"], name="unique_dated_posting_run")]
        ordering = ["-scheduled_at"]


class PostingCursor(models.Model):
    channel = models.ForeignKey(
        TelegramChannel,
        verbose_name="Kanal",
        on_delete=models.CASCADE,
        related_name="cursors",
    )
    rule = models.ForeignKey(
        PostingRule,
        verbose_name="Qoida",
        on_delete=models.CASCADE,
        related_name="cursors",
    )
    cursor_key = models.CharField("Cursor kaliti", max_length=255)
    last_product_id = models.PositiveIntegerField("Oxirgi mahsulot ID", null=True, blank=True)
    last_position = models.PositiveIntegerField("Oxirgi pozitsiya", default=0)
    cycle_no = models.PositiveIntegerField("Aylanish raqami", default=1)
    updated_at = models.DateTimeField("Yangilangan vaqt", auto_now=True)

    class Meta:
        verbose_name = "Post navbati"
        verbose_name_plural = "Post navbatlari"
        unique_together = ("channel", "rule", "cursor_key")
        ordering = ["channel__name", "rule__name"]

    def __str__(self):
        return f"{self.channel} / {self.rule} / {self.cursor_key}"


class PostingHistory(models.Model):
    channel = models.ForeignKey(
        TelegramChannel,
        verbose_name="Kanal",
        on_delete=models.CASCADE,
        related_name="posting_history",
    )
    rule = models.ForeignKey(
        PostingRule,
        verbose_name="Qoida",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="posting_history",
    )
    product_ids_text = models.TextField("Mahsulot ID lar", blank=True)
    products_snapshot = models.TextField("Mahsulotlar snapshot", blank=True)
    posted_at = models.DateTimeField("Jo‘natilgan vaqt", default=timezone.now)
    status = models.CharField("Holat", max_length=20, choices=STATUS_CHOICES, default="draft")
    telegram_message_id = models.CharField("Telegram message ID", max_length=255, blank=True)
    used_fallback = models.BooleanField("Fallback ishlatildi", default=False)
    error_message = models.TextField("Xato matni", blank=True)

    class Meta:
        verbose_name = "Post tarixi"
        verbose_name_plural = "Post tarixi"
        ordering = ["-posted_at"]

    def __str__(self):
        return f"{self.channel} / {self.posted_at:%Y-%m-%d %H:%M}"


class WeeklyPostPlan(models.Model):
    date = models.DateField("Post sanasi", db_index=True)
    channel = models.ForeignKey(TelegramChannel, on_delete=models.CASCADE, verbose_name="Kanal")
    rule = models.ForeignKey(PostingRule, on_delete=models.CASCADE, verbose_name="Post turi")
    target_count = models.PositiveIntegerField("Kerakli mahsulotlar")
    sent_at = models.DateTimeField("Yuborilgan vaqt", null=True, blank=True)
    history = models.ForeignKey(PostingHistory, on_delete=models.SET_NULL, null=True, blank=True)
    last_error = models.TextField("Oxirgi xabar", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Haftalik post rejasi"
        verbose_name_plural = "Haftalik post rejalari"
        ordering = ["date", "channel__name", "rule__name"]
        constraints = [models.UniqueConstraint(fields=["date", "channel", "rule"], name="unique_weekly_post_slot")]

    def __str__(self):
        return f"{self.date} / {self.channel} / {self.rule}"


class PlannedProduct(models.Model):
    plan = models.ForeignKey(WeeklyPostPlan, on_delete=models.CASCADE, related_name="items", verbose_name="Reja")
    product = models.ForeignKey("products.Product", on_delete=models.PROTECT, verbose_name="Mahsulot")
    position = models.PositiveIntegerField("Tartib")

    class Meta:
        verbose_name = "Haftalik post mahsuloti"
        verbose_name_plural = "Haftalik post mahsulotlari"
        ordering = ["plan__date", "plan_id", "position"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "position"], name="unique_planned_position"),
            models.UniqueConstraint(fields=["plan", "product"], name="unique_planned_product"),
        ]

    def __str__(self):
        return str(self.product)
