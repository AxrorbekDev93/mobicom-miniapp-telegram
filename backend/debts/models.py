from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class DebtLimit(models.Model):
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="debt_limits",
    )
    sap_id = models.CharField(max_length=64, db_index=True)
    limit_amount_usd = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    note = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_debt_limits",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_debt_limits",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "debt_limits"
        verbose_name = "Debt Limit"
        verbose_name_plural = "Debt Limits"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["sap_id"]),
            models.Index(fields=["is_active"]),
        ]

    def __str__(self):
        return f"{self.sap_id} | limit {self.limit_amount_usd} USD"



class DebtDailySession(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_READY = "ready"
    STATUS_SENT = "sent"

    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_READY, "Ready"),
        (STATUS_SENT, "Sent"),
    ]

    session_date = models.DateField(db_index=True, unique=True)
    title = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        db_index=True,
    )

    debt_files_count = models.PositiveIntegerField(default=0)
    payment_files_count = models.PositiveIntegerField(default=0)
    total_customers = models.PositiveIntegerField(default=0)
    changed_customers_count = models.PositiveIntegerField(default=0)
    calculated_at = models.DateTimeField(null=True, blank=True)
    calculation_log = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="debt_daily_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "debt_daily_sessions"
        verbose_name = "Debt Daily Session"
        verbose_name_plural = "Debt Daily Sessions"
        ordering = ["-session_date"]

    def __str__(self):
        return f"{self.session_date} | {self.status}"


class DebtImportBatch(models.Model):
    IMPORT_TYPE_DEBT = "debt"
    IMPORT_TYPE_PAYMENT = "payment"
    IMPORT_TYPE_CHOICES = [
        (IMPORT_TYPE_DEBT, "Debt"),
        (IMPORT_TYPE_PAYMENT, "Payment"),
    ]

    STATUS_UPLOADED = "uploaded"
    STATUS_PREVIEWED = "previewed"
    STATUS_PROCESSING = "processing"
    STATUS_COMPLETED = "completed"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_UPLOADED, "Uploaded"),
        (STATUS_PREVIEWED, "Previewed"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_FAILED, "Failed"),
    ]

    import_type = models.CharField(max_length=20, choices=IMPORT_TYPE_CHOICES)
    file = models.FileField(upload_to="debt_imports/%Y/%m/%d/")
    original_filename = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_UPLOADED,
        db_index=True,
    )

    total_rows = models.PositiveIntegerField(default=0)
    valid_rows = models.PositiveIntegerField(default=0)
    invalid_rows = models.PositiveIntegerField(default=0)
    duplicate_rows = models.PositiveIntegerField(default=0)
    imported_rows = models.PositiveIntegerField(default=0)

    daily_session = models.ForeignKey(
        "debts.DebtDailySession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="batches",
    )

    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="debt_import_batches",
    )

    preview_json = models.JSONField(default=dict, blank=True)
    result_log = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "debt_import_batches"
        verbose_name = "Debt Import Batch"
        verbose_name_plural = "Debt Import Batches"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["import_type"]),
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
        ]

    def save(self, *args, **kwargs):
        old_session_id = None

        if self.pk:
            old_session_id = (
                DebtImportBatch.objects
                .filter(pk=self.pk)
                .values_list("daily_session_id", flat=True)
                .first()
            )

        if self.file and not self.original_filename:
            self.original_filename = self.file.name.split("/")[-1]

        super().save(*args, **kwargs)

        update_daily_session_stats(self.daily_session)

        if old_session_id and old_session_id != self.daily_session_id:
            old_session = DebtDailySession.objects.filter(pk=old_session_id).first()
            update_daily_session_stats(old_session)

    def __str__(self):
        return f"#{self.pk} | {self.import_type} | {self.status}"



def update_daily_session_stats(session):
    if not session:
        return

    batches = session.batches.all()

    session.debt_files_count = batches.filter(
        import_type=DebtImportBatch.IMPORT_TYPE_DEBT
    ).count()

    session.payment_files_count = batches.filter(
        import_type=DebtImportBatch.IMPORT_TYPE_PAYMENT
    ).count()

    customer_ids = set()

    for batch in batches:
        rows = (batch.preview_json or {}).get("rows", [])

        for row in rows:
            payload = row.get("payload") or {}
            customer_id = payload.get("customer_id")

            if customer_id:
                customer_ids.add(customer_id)

    session.total_customers = len(customer_ids)

    DebtDailySession.objects.filter(pk=session.pk).update(
        debt_files_count=session.debt_files_count,
        payment_files_count=session.payment_files_count,
        total_customers=session.total_customers,
    )



class DebtDailyNotificationLog(models.Model):
    session = models.ForeignKey(
        "debts.DebtDailySession",
        on_delete=models.CASCADE,
        related_name="notification_logs",
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="debt_daily_notification_logs",
    )

    balance_usd = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sent_at = models.DateTimeField(null=True, blank=True)
    is_sent = models.BooleanField(default=False)

    error_text = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "debt_daily_notification_logs"
        verbose_name = "Debt Daily Notification Log"
        verbose_name_plural = "Debt Daily Notification Logs"
        unique_together = ("session", "customer")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.session_id} | {self.customer_id} | {self.balance_usd}"


class DebtLedgerEntry(models.Model):
    TX_TYPE_DEBT = "debt"
    TX_TYPE_PAYMENT = "payment"
    TX_TYPE_ADJUSTMENT = "adjustment"
    TX_TYPE_CHOICES = [
        (TX_TYPE_DEBT, "Qarz"),
        (TX_TYPE_PAYMENT, "To‘lov"),
        (TX_TYPE_ADJUSTMENT, "Tuzatish"),
    ]

    SOURCE_EXCEL = "excel"
    SOURCE_MANUAL = "manual"
    SOURCE_CHOICES = [
        (SOURCE_EXCEL, "Excel"),
        (SOURCE_MANUAL, "Manual"),
    ]

    STATUS_PENDING_CUSTOMER = "pending_customer"
    STATUS_CONFIRMED = "confirmed"
    STATUS_REJECTED = "rejected"
    STATUS_EDITED = "edited"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING_CUSTOMER, "Mijoz tasdig‘ida"),
        (STATUS_CONFIRMED, "Tasdiqlangan"),
        (STATUS_REJECTED, "Rad etilgan"),
        (STATUS_EDITED, "Tahrirlangan"),
        (STATUS_CANCELLED, "Bekor qilingan"),
    ]

    external_debt_id = models.CharField(max_length=100, unique=True)
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="debt_ledger_entries",
    )
    sap_id = models.CharField(max_length=64, db_index=True)
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.CASCADE,
        related_name="debt_ledger_entries",
    )

    tx_type = models.CharField(max_length=20, choices=TX_TYPE_CHOICES, db_index=True)
    amount_usd = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )

    tx_date = models.DateField(db_index=True)
    due_date = models.DateField(null=True, blank=True)
    debt_days = models.PositiveIntegerField(default=0)

    note = models.TextField(blank=True, null=True)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_EXCEL)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING_CUSTOMER,
        db_index=True,
    )
    rejection_reason = models.TextField(blank=True, null=True)

    customer_message_id = models.CharField(max_length=128, blank=True, null=True)
    reminder_count = models.PositiveIntegerField(default=0)
    last_reminder_at = models.DateTimeField(null=True, blank=True)

    import_batch = models.ForeignKey(
        DebtImportBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ledger_entries",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_debt_ledger_entries",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_debt_ledger_entries",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "debt_ledger_entries"
        verbose_name = "Debt Ledger Entry"
        verbose_name_plural = "Debt Ledger Entries"
        ordering = ["-tx_date", "-created_at"]
        indexes = [
            models.Index(fields=["sap_id"]),
            models.Index(fields=["status"]),
            models.Index(fields=["tx_type"]),
            models.Index(fields=["tx_date"]),
            models.Index(fields=["store"]),
            models.Index(fields=["customer", "tx_date"]),
            models.Index(fields=["customer", "store", "status"]),
        ]

    def __str__(self):
        return f"{self.external_debt_id} | {self.sap_id} | {self.tx_type} | {self.amount_usd}"


class DebtDispute(models.Model):
    STATUS_OPEN = "open"
    STATUS_REVIEWING = "reviewing"
    STATUS_RESOLVED_CONFIRMED = "resolved_confirmed"
    STATUS_RESOLVED_CANCELLED = "resolved_cancelled"
    STATUS_RESOLVED_EDITED = "resolved_edited"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_REVIEWING, "Reviewing"),
        (STATUS_RESOLVED_CONFIRMED, "Resolved confirmed"),
        (STATUS_RESOLVED_CANCELLED, "Resolved cancelled"),
        (STATUS_RESOLVED_EDITED, "Resolved edited"),
    ]

    ledger_entry = models.OneToOneField(
        DebtLedgerEntry,
        on_delete=models.CASCADE,
        related_name="dispute",
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="debt_disputes",
    )
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.CASCADE,
        related_name="debt_disputes",
    )
    reason = models.TextField()
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    resolved_note = models.TextField(blank=True, null=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_debt_disputes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "debt_disputes"
        verbose_name = "Debt Dispute"
        verbose_name_plural = "Debt Disputes"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"Dispute #{self.pk} | entry #{self.ledger_entry_id}"


class DebtAuditLog(models.Model):
    ACTION_IMPORTED = "imported"
    ACTION_EDITED = "edited"
    ACTION_CONFIRMED = "confirmed"
    ACTION_REJECTED = "rejected"
    ACTION_CANCELLED = "cancelled"
    ACTION_REMINDER_SENT = "reminder_sent"
    ACTION_LIMIT_UPDATED = "limit_updated"
    ACTION_CHOICES = [
        (ACTION_IMPORTED, "Import qilingan"),
        (ACTION_EDITED, "Tahrirlangan"),
        (ACTION_CONFIRMED, "Tasdiqlangan"),
        (ACTION_REJECTED, "Rad etilgan"),
        (ACTION_CANCELLED, "Bekor qilingan"),
        (ACTION_REMINDER_SENT, "Eslatma yuborilgan"),
        (ACTION_LIMIT_UPDATED, "Limit yangilangan"),
    ]

    ledger_entry = models.ForeignKey(
        DebtLedgerEntry,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    action_type = models.CharField(max_length=30, choices=ACTION_CHOICES, db_index=True)
    old_data = models.JSONField(default=dict, blank=True)
    new_data = models.JSONField(default=dict, blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="debt_audit_logs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "debt_audit_logs"
        verbose_name = "Debt Audit Log"
        verbose_name_plural = "Debt Audit Logs"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action_type"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"{self.action_type} | log #{self.pk}"
