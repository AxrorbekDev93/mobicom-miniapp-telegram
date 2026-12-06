from django.db import models


class ExcelImportLog(models.Model):
    TYPE_PRODUCTS = "products"
    TYPE_PRICES = "prices"
    TYPE_STOCKS = "stocks"
    TYPE_PERSONAL_SALES = "personal_sales"
    TYPE_GLOBAL_SALES = "global_sales"

    IMPORT_TYPE_CHOICES = [
        (TYPE_PRODUCTS, "Products"),
        (TYPE_PRICES, "Prices"),
        (TYPE_STOCKS, "Stocks"),
        (TYPE_PERSONAL_SALES, "Personal Sales"),
        (TYPE_GLOBAL_SALES, "Global Sales"),
    ]

    STATUS_PENDING = "pending"
    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SUCCESS, "Success"),
        (STATUS_FAILED, "Failed"),
    ]

    import_type = models.CharField(max_length=50, choices=IMPORT_TYPE_CHOICES)
    filename = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)

    total_rows = models.PositiveIntegerField(default=0)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)

    message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "excel_import_logs"
        ordering = ["-created_at"]
        verbose_name = "Excel Import Log"
        verbose_name_plural = "Excel Import Logs"

    def __str__(self):
        return f"{self.import_type} | {self.filename} | {self.status}"
