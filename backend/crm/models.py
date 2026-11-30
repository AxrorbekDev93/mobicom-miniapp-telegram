from django.conf import settings
from django.db import models


class CRMImportBatch(models.Model):
    STATUS_UPLOADED = "uploaded"
    STATUS_IMPORTED = "imported"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_UPLOADED, "Yuklandi"),
        (STATUS_IMPORTED, "Import qilindi"),
        (STATUS_FAILED, "Xatolik"),
    ]

    title = models.CharField(max_length=255, blank=True, default="")
    file = models.FileField(upload_to="crm/imports/%Y/%m/%d/", blank=True, null=True)
    original_filename = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_UPLOADED)

    total_rows = models.PositiveIntegerField(default=0)
    imported_rows = models.PositiveIntegerField(default=0)
    invalid_rows = models.PositiveIntegerField(default=0)

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_import_batches",
    )

    result_log = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "CRM import"
        verbose_name_plural = "CRM importlar"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title or f"CRM import #{self.pk}"


class CRMCustomerRow(models.Model):
    STATUS_NEW = "new"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_CONTACTED = "contacted"
    STATUS_NO_ANSWER = "no_answer"
    STATUS_PROBLEM = "problem"
    STATUS_RESOLVED = "resolved"
    STATUS_CLOSED = "closed"

    STATUS_CHOICES = [
        (STATUS_NEW, "Yangi"),
        (STATUS_IN_PROGRESS, "Jarayonda"),
        (STATUS_CONTACTED, "Gaplashildi"),
        (STATUS_NO_ANSWER, "Javob bermadi"),
        (STATUS_PROBLEM, "Muammo bor"),
        (STATUS_RESOLVED, "Yechim berildi"),
        (STATUS_CLOSED, "Yopildi"),
    ]

    SEGMENT_ACTIVE = "active"
    SEGMENT_DECREASED = "decreased"
    SEGMENT_LOST = "lost"
    SEGMENT_RETURNED = "returned"
    SEGMENT_POTENTIAL = "potential"

    SEGMENT_CHOICES = [
        (SEGMENT_ACTIVE, "Aktiv"),
        (SEGMENT_DECREASED, "Savdosi pasaygan"),
        (SEGMENT_LOST, "Yo‘qolgan"),
        (SEGMENT_RETURNED, "Qayta tiklangan"),
        (SEGMENT_POTENTIAL, "Potensial"),
    ]

    import_batch = models.ForeignKey(
        CRMImportBatch,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rows",
    )

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_rows",
    )

    sap_id = models.CharField(max_length=100, db_index=True)
    customer_name = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=50, blank=True, default="")
    store_name = models.CharField(max_length=255, blank=True, default="")
    store_code = models.CharField(max_length=20, blank=True, default="", db_index=True)
    region = models.CharField(max_length=100, blank=True, default="")

    sales_2025 = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    sales_2026 = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    last_order_at = models.DateTimeField(null=True, blank=True)

    responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_customer_rows",
    )

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_NEW)
    segment = models.CharField(max_length=30, choices=SEGMENT_CHOICES, blank=True, default="")

    last_contact_at = models.DateTimeField(null=True, blank=True)
    next_contact_at = models.DateTimeField(null=True, blank=True)

    note = models.TextField(blank=True, default="")

    extra_data = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_crm_customer_rows",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "CRM mijoz qatori"
        verbose_name_plural = "CRM mijozlar jadvali"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["sap_id"]),
            models.Index(fields=["phone"]),
            models.Index(fields=["store_code"]),
            models.Index(fields=["status"]),
            models.Index(fields=["segment"]),
            models.Index(fields=["next_contact_at"]),
        ]

    def __str__(self):
        return f"{self.customer_name or self.store_name} | {self.sap_id}"


class CRMIssue(models.Model):
    TYPE_PRICE = "price"
    TYPE_PRODUCT = "product"
    TYPE_DEBT = "debt"
    TYPE_BONUS = "bonus"
    TYPE_STAFF = "staff"
    TYPE_DIS = "dis"
    TYPE_BLOCK = "block"
    TYPE_OTHER = "other"

    ISSUE_TYPE_CHOICES = [
        (TYPE_PRICE, "Narx"),
        (TYPE_PRODUCT, "Mahsulot"),
        (TYPE_DEBT, "Nasiya / qarzdorlik"),
        (TYPE_BONUS, "Bonus / chegirma"),
        (TYPE_STAFF, "Hodim"),
        (TYPE_DIS, "DIS"),
        (TYPE_BLOCK, "Blok"),
        (TYPE_OTHER, "Boshqa"),
    ]

    STATUS_NEW = "new"
    STATUS_SENT = "sent"
    STATUS_WAITING = "waiting"
    STATUS_ANSWERED = "answered"
    STATUS_RESOLVED = "resolved"
    STATUS_CLOSED = "closed"

    STATUS_CHOICES = [
        (STATUS_NEW, "Yangi"),
        (STATUS_SENT, "Yuborildi"),
        (STATUS_WAITING, "Javob kutilmoqda"),
        (STATUS_ANSWERED, "Javob olindi"),
        (STATUS_RESOLVED, "Yechim berildi"),
        (STATUS_CLOSED, "Yopildi"),
    ]

    crm_row = models.ForeignKey(
        CRMCustomerRow,
        on_delete=models.CASCADE,
        related_name="issues",
    )

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_issues",
    )

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_issues",
    )

    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_issues",
    )

    issue_type = models.CharField(max_length=30, choices=ISSUE_TYPE_CHOICES)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_NEW)

    description = models.TextField()
    solution_note = models.TextField(blank=True, default="")
    customer_response_script = models.TextField(blank=True, default="")

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_crm_issues",
    )

    deadline_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    telegram_chat_id = models.CharField(max_length=100, blank=True, default="")
    telegram_message_id = models.CharField(max_length=100, blank=True, default="")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_crm_issues",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "CRM muammo"
        verbose_name_plural = "CRM muammolar"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["issue_type"]),
            models.Index(fields=["status"]),
            models.Index(fields=["deadline_at"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"{self.crm_row.sap_id} | {self.get_issue_type_display()} | {self.get_status_display()}"


class CRMTask(models.Model):
    STATUS_OPEN = "open"
    STATUS_DONE = "done"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_OPEN, "Ochiq"),
        (STATUS_DONE, "Bajarildi"),
        (STATUS_CANCELLED, "Bekor qilindi"),
    ]

    crm_row = models.ForeignKey(
        CRMCustomerRow,
        on_delete=models.CASCADE,
        related_name="tasks",
    )

    issue = models.ForeignKey(
        CRMIssue,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tasks",
    )

    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="crm_tasks",
    )

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)

    due_at = models.DateTimeField(null=True, blank=True)
    done_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_crm_tasks",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "CRM task"
        verbose_name_plural = "CRM tasklar"
        ordering = ["status", "due_at", "-created_at"]
        indexes = [
            models.Index(fields=["status"]),
            models.Index(fields=["due_at"]),
        ]

    def __str__(self):
        return self.title


class CRMComment(models.Model):
    crm_row = models.ForeignKey(
        CRMCustomerRow,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    issue = models.ForeignKey(
        CRMIssue,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="comments",
    )

    text = models.TextField()
    file = models.FileField(upload_to="crm/comments/%Y/%m/%d/", null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_comments",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "CRM izoh"
        verbose_name_plural = "CRM izohlar"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.crm_row.sap_id} | {self.created_at:%Y-%m-%d %H:%M}"
