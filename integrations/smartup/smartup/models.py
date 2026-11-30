from django.core.exceptions import ValidationError
from django.db import models


class SyncStatus(models.TextChoices):
    DRY_RUN_READY = "dry_run_ready", "Sinov uchun tayyor"
    UNKNOWN_WRITE_RESULT = "unknown_write_result", "Yuborish natijasi noma’lum"
    MANUAL_REVIEW = "manual_review", "Qo‘lda tekshirish kerak"
    PENDING = "pending", "Navbatda"
    PROCESSING = "processing", "Yuborilmoqda"
    WAITING_SMARTUP = "waiting_smartup", "Smartup ishlashi kutilmoqda"
    RETRY = "retry", "Qayta uriniladi"
    SYNCED = "synced", "Smartupga yuborildi"
    BLOCKED = "blocked", "E’tibor talab qiladi"
    FAILED = "failed", "Xatolik"
    WAITING_COMPARISON = "waiting_comparison", "Tekshiruv kutilmoqda"
    COMPARING = "comparing", "Tekshirilmoqda"
    COMPARED = "compared", "Tekshirildi"
    COMPARE_RETRY = "compare_retry", "Tekshiruv qayta uriniladi"
    ARCHIVE_NOT_FOUND = "archive_not_found", "Arxivdan topilmadi"


class SmartupOrderSync(models.Model):
    # Preserve the historical one-to-one root; leaf deliveries share its order.
    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT,
                                related_name="smartup_delivery_root", verbose_name="Mini App buyurtmasi", null=True, blank=True)
    parent = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")
    store_code = models.CharField(max_length=20, blank=True)
    original_amounts = models.JSONField(default=dict, blank=True)
    comparison_report = models.JSONField(default=dict, blank=True)
    mini_app_order_number = models.CharField("Mini App buyurtma raqami", max_length=50)
    status = models.CharField("Holat", max_length=32, choices=SyncStatus.choices,
                              default=SyncStatus.PENDING)
    attempt_count = models.PositiveIntegerField("Urinishlar soni", default=0)
    next_attempt_at = models.DateTimeField("Keyingi urinish", null=True, blank=True)
    telegram_next_attempt_at = models.DateTimeField(null=True, blank=True, db_index=True)
    locked_until = models.DateTimeField("Bandlik muddati", null=True, blank=True)
    lock_token = models.UUIDField("Bandlik belgisi", null=True, blank=True, editable=False)
    last_error_code = models.CharField("Oxirgi xato kodi", max_length=64, blank=True)
    last_error_message = models.TextField("Oxirgi xato izohi", blank=True)
    smartup_order_id = models.CharField("Smartup buyurtma IDsi", max_length=255, blank=True)
    dry_run_payload = models.JSONField("Sinov ma’lumotlari", default=dict, blank=True)
    validation_report = models.JSONField("Payload tekshiruvi", default=dict, blank=True)
    payload_validated_at = models.DateTimeField("Payload tekshirilgan vaqt", null=True, blank=True)
    write_started_at = models.DateTimeField("Yuborish boshlangan vaqt", null=True, blank=True)
    payload_version = models.PositiveIntegerField("Ma’lumot formati versiyasi", default=1)
    payload_hash = models.CharField("Asl nusxa nazorat xeshi", max_length=64, blank=True)
    created_at = models.DateTimeField("Yaratilgan vaqt", auto_now_add=True)
    updated_at = models.DateTimeField("Yangilangan vaqt", auto_now=True)
    synced_at = models.DateTimeField("Yuborilgan vaqt", null=True, blank=True)
    compare_after = models.DateTimeField("Tekshiruv boshlanish vaqti", null=True, blank=True)
    compared_at = models.DateTimeField("Tekshirilgan vaqt", null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(check=(models.Q(order__isnull=False, parent__isnull=True) |
                                          models.Q(order__isnull=True, parent__isnull=False)),
                                   name="smartup_root_or_child"),
            models.UniqueConstraint(fields=["parent", "store_code"], name="smartup_child_store_unique"),
        ]
        verbose_name = "Buyurtma sinxronlash yozuvi"
        verbose_name_plural = "Buyurtma sinxronlash yozuvlari"
        indexes = [models.Index(fields=["status", "next_attempt_at"], name="smartup_sync_due_idx"),
                   models.Index(fields=["status", "locked_until"], name="smartup_sync_lease_idx")]

    @property
    def source_order(self):
        return self.order if self.order_id else self.parent.order

    def __str__(self):
        return self.mini_app_order_number


class ImmutableSnapshotQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Asl nusxani o‘zgartirish mumkin emas.")

    def delete(self):
        raise ValidationError("Asl nusxani o‘chirish mumkin emas.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Asl nusxani o‘zgartirish mumkin emas.")

    def bulk_create(self, objs, **kwargs):
        if kwargs.get("update_conflicts"):
            raise ValidationError("Asl nusxani o‘zgartirish mumkin emas.")
        return super().bulk_create(objs, **kwargs)


class SmartupOrderItemSnapshot(models.Model):
    sync = models.ForeignKey(SmartupOrderSync, on_delete=models.PROTECT,
                             related_name="original_items", verbose_name="Sinxronlash yozuvi")
    source_order_item_id = models.PositiveBigIntegerField("Asl buyurtma qatori IDsi")
    product_sap_id = models.CharField("Mahsulot SAP kodi", max_length=100)
    product_name = models.CharField("Mahsulot nomi", max_length=255)
    store_code = models.CharField("Filial kodi", max_length=20, blank=True)
    store_name = models.CharField("Filial nomi", max_length=255, blank=True)
    source_type = models.CharField("Mahsulot manbasi", max_length=20,
                                  choices=[("local", "Mahalliy filial"), ("tashkent", "Toshkent ombori")])
    quantity = models.PositiveIntegerField("Asl miqdor")
    price_type = models.CharField("Narx turi", max_length=20)
    base_price = models.DecimalField("Asosiy narx", max_digits=12, decimal_places=2)
    final_price = models.DecimalField("Yakuniy narx", max_digits=12, decimal_places=2)
    discount_percent = models.DecimalField("Chegirma foizi", max_digits=5, decimal_places=2)
    line_total = models.DecimalField("Qator summasi", max_digits=14, decimal_places=2)
    created_at = models.DateTimeField("Nusxa olingan vaqt", auto_now_add=True)
    objects = ImmutableSnapshotQuerySet.as_manager()

    class Meta:
        verbose_name = "Buyurtma qatorining asl nusxasi"
        verbose_name_plural = "Buyurtma qatorlarining asl nusxalari"
        constraints = [models.UniqueConstraint(fields=["sync", "source_order_item_id"],
                                                name="smartup_snapshot_item_unique")]

    def save(self, *args, **kwargs):
        if not self._state.adding or (self.pk and type(self).objects.filter(pk=self.pk).exists()):
            raise ValidationError("Asl nusxani o‘zgartirish mumkin emas.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Asl nusxani o‘chirish mumkin emas.")

    def __str__(self):
        return f"{self.product_name} — {self.quantity}"


class SmartupSyncAttempt(models.Model):
    class Outcome(models.TextChoices):
        DRY_RUN_READY = "dry_run_ready", "Sinov uchun tayyor"
        UNKNOWN_WRITE_RESULT = "unknown_write_result", "Yuborish natijasi noma’lum"
        PROCESSING = "processing", "Bajarilmoqda"
        RETRY = "retry", "Qayta uriniladi"
        WAITING = "waiting_smartup", "Smartup ishlashi kutilmoqda"
        BLOCKED = "blocked", "E’tibor talab qiladi"
        FAILED = "failed", "Xatolik"
        SYNCED = "synced", "Smartupga yuborildi"
        EXPIRED = "expired", "Bandlik muddati tugagan"

    sync = models.ForeignKey(SmartupOrderSync, on_delete=models.PROTECT,
                             related_name="attempts", verbose_name="Sinxronlash yozuvi")
    number = models.PositiveIntegerField("Urinish tartibi")
    lock_token = models.UUIDField("Bandlik belgisi", editable=False)
    outcome = models.CharField("Natija", max_length=32, choices=Outcome.choices,
                               default=Outcome.PROCESSING)
    error_code = models.CharField("Xato kodi", max_length=64, blank=True)
    error_message = models.TextField("Xato izohi", blank=True)
    started_at = models.DateTimeField("Boshlangan vaqt", auto_now_add=True)
    finished_at = models.DateTimeField("Tugagan vaqt", null=True, blank=True)

    class Meta:
        verbose_name = "Yuborish urinishi"
        verbose_name_plural = "Yuborish urinishlari"
        constraints = [models.UniqueConstraint(fields=["sync", "number"],
                                                name="smartup_attempt_number_unique")]

    def __str__(self):
        return f"{self.sync_id} — {self.number}"


class SmartupStoreMapping(models.Model):
    store = models.OneToOneField("stores.Store", to_field="store_code", db_column="store_code",
                                on_delete=models.PROTECT, related_name="smartup_mapping",
                                verbose_name="Mahalliy filial kodi")
    smartup_workplace_code = models.CharField("Smartup ish joyi IDsi yoki kodi", max_length=100)
    smartup_workplace_name = models.CharField("Smartup ish joyi nomi", max_length=255, blank=True)
    smartup_warehouse_code = models.CharField("Smartup ombor IDsi yoki kodi", max_length=100)
    smartup_warehouse_name = models.CharField("Smartup ombor nomi", max_length=255, blank=True)
    smartup_representative_code = models.CharField("Smartup vakil IDsi yoki kodi", max_length=100)
    smartup_representative_name = models.CharField("Smartup vakil nomi", max_length=255, blank=True)
    service_warehouse_id = models.CharField("Servis ombor IDsi", max_length=100, blank=True)
    service_warehouse_name = models.CharField("Servis ombor nomi", max_length=255, blank=True)
    price_type_id = models.CharField("Narx turi IDsi", max_length=100, blank=True)
    price_type_name = models.CharField("Narx turi nomi", max_length=255, blank=True)
    expeditor_id = models.CharField("Dostavkachi IDsi", max_length=100, blank=True)
    expeditor_name = models.CharField("Dostavkachi nomi", max_length=255, blank=True)
    payment_type_id = models.CharField("To‘lov turi IDsi", max_length=100, blank=True)
    payment_type_name = models.CharField("To‘lov turi nomi", max_length=255, blank=True)
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Filial mosligi"
        verbose_name_plural = "Filial mosliklari"

    def __str__(self):
        return str(self.store_id)


class SmartupOrderItemComparison(models.Model):
    class ChangeType(models.TextChoices):
        UNCHANGED = "unchanged", "O‘zgarmagan"
        REMOVED = "removed", "Olib tashlangan"
        ADDED = "added", "Qo‘shilgan"
        DECREASED = "quantity_decreased", "Miqdori kamaygan"
        INCREASED = "quantity_increased", "Miqdori oshgan"

    sync = models.ForeignKey(SmartupOrderSync, on_delete=models.PROTECT,
                             related_name="comparisons", verbose_name="Sinxronlash yozuvi")
    original_item = models.ForeignKey(SmartupOrderItemSnapshot, on_delete=models.PROTECT,
                                     null=True, blank=True, verbose_name="Asl qator")
    product_identifier = models.CharField("Mahsulot identifikatori", max_length=255)
    store_code = models.CharField("Filial kodi", max_length=20, blank=True)
    original_quantity = models.DecimalField("Asl miqdor", max_digits=18, decimal_places=3)
    final_quantity = models.DecimalField("Yakuniy miqdor", max_digits=18, decimal_places=3)
    difference = models.DecimalField("Miqdor farqi", max_digits=18, decimal_places=3)
    change_type = models.CharField("O‘zgarish turi", max_length=32, choices=ChangeType.choices)
    created_at = models.DateTimeField("Tekshirilgan vaqt", auto_now_add=True)

    class Meta:
        verbose_name = "Buyurtma qatori tekshiruvi"
        verbose_name_plural = "Buyurtma qatorlari tekshiruvlari"


class SmartupCustomerMapping(models.Model):
    customer = models.OneToOneField("customers.Customer", on_delete=models.PROTECT, verbose_name="Mijoz")
    smartup_person_id = models.CharField("Smartup mijoz IDsi", max_length=100)
    smartup_name = models.CharField("Smartup mijoz nomi", max_length=255, blank=True)
    verified_at = models.DateTimeField("Tasdiqlangan vaqt", null=True, blank=True)
    is_active = models.BooleanField("Faol", default=True)

    class Meta:
        verbose_name = "Mijoz mosligi"
        verbose_name_plural = "Mijoz mosliklari"

    def __str__(self):
        return str(self.customer_id)


class SmartupArchiveSnapshot(models.Model):
    sync = models.ForeignKey(SmartupOrderSync, on_delete=models.PROTECT, related_name="archive_snapshots", verbose_name="Sinxronlash yozuvi")
    smartup_order_id = models.CharField("Smartup buyurtma IDsi", max_length=255)
    products = models.JSONField("Arxiv mahsulotlari va alohida miqdorlari", default=list)
    deal_data = models.JSONField(default=dict, blank=True)
    captured_at = models.DateTimeField("Olingan vaqt", auto_now_add=True)
    quantity_policy = models.CharField("Yakuniy miqdor qoidasi", max_length=50, default="unresolved")

    class Meta:
        verbose_name = "Arxiv nusxasi"
        verbose_name_plural = "Arxiv nusxalari"


class SmartupSentSnapshot(models.Model):
    """Write intent committed before finalization; never overwritten on retries."""
    sync = models.OneToOneField(SmartupOrderSync, on_delete=models.PROTECT, related_name="sent_snapshot")
    payload = models.JSONField()
    report = models.JSONField()
    payload_hash = models.CharField(max_length=64)
    source_hash = models.CharField(max_length=64)
    attempt_number = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    objects = ImmutableSnapshotQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if not self._state.adding or (self.pk and type(self).objects.filter(pk=self.pk).exists()):
            raise ValidationError("Yuborish nusxasini o‘zgartirish mumkin emas.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Yuborish nusxasini o‘chirish mumkin emas.")


class ReconciliationQuerySet(models.QuerySet):
    def update(self, **kwargs):
        if {'contract', 'deal_id', 'sync', 'sync_id'} & kwargs.keys():
            raise ValidationError('Confirmed SENT contract is immutable')
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if {'contract', 'deal_id', 'sync', 'sync_id'} & set(fields):
            raise ValidationError('Confirmed SENT contract is immutable')
        return super().bulk_update(objs, fields, batch_size)

    def bulk_create(self, objs, **kwargs):
        if kwargs.get('update_conflicts'):
            raise ValidationError('Confirmed SENT contract is immutable')
        return super().bulk_create(objs, **kwargs)

    def delete(self):
        raise ValidationError('Confirmed SENT contract is immutable')


class SmartupReconciliation(models.Model):
    objects = ReconciliationQuerySet.as_manager()

    def delete(self, *args, **kwargs):
        raise ValidationError('Confirmed SENT contract is immutable')

    sync = models.OneToOneField(SmartupOrderSync, on_delete=models.PROTECT, related_name="reconciliation")
    deal_id = models.CharField(max_length=255, unique=True)
    contract = models.JSONField()  # immutable confirmed SENT contract
    state = models.CharField(max_length=32, default="WAITING_FOR_ARCHIVE")
    archive_check_attempt = models.PositiveIntegerField(default=0)
    next_check_at = models.DateTimeField(db_index=True)
    checked_at = models.DateTimeField(null=True)
    new_state_notified_at = models.DateTimeField(null=True)
    locked_until = models.DateTimeField(null=True)
    lock_token = models.UUIDField(null=True)
    completed_at = models.DateTimeField(null=True)
    last_error = models.CharField(max_length=64, blank=True)

    def save(self, *args, **kwargs):
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.contract != self.contract or old.deal_id != self.deal_id or old.sync_id != self.sync_id:
                raise ValidationError("Confirmed SENT contract is immutable")
        return super().save(*args, **kwargs)


class SmartupReconciliationEvent(models.Model):
    reconciliation = models.ForeignKey(SmartupReconciliation, on_delete=models.PROTECT, related_name="events")
    event = models.CharField(max_length=64)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    notification_pending = models.BooleanField(default=False)
    notified_at = models.DateTimeField(null=True)
    notification_lease_until = models.DateTimeField(null=True)
    notification_token = models.UUIDField(null=True)


class SmartupCorrection(models.Model):
    import uuid
    correction_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reconciliation = models.ForeignKey(SmartupReconciliation, on_delete=models.PROTECT, related_name="corrections")
    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT)
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT)
    idempotency_key = models.CharField(max_length=64, unique=True)
    correction_type = models.CharField(max_length=40)
    product_sap_id = models.CharField(max_length=100, blank=True)
    smartup_product_id = models.CharField(max_length=100, blank=True)
    qty_delta = models.DecimalField(max_digits=18, decimal_places=3, null=True)
    refund_amount = models.DecimalField(max_digits=18, decimal_places=2)
    reason = models.JSONField(default=dict)
    status = models.CharField(max_length=20, default="PENDING", db_index=True)
    loyalty_transaction_id = models.CharField(max_length=255, blank=True, null=True)
    failure_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True)
    next_attempt_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.CheckConstraint(check=models.Q(refund_amount__gte=0), name='smartup_refund_nonnegative')]


class SmartupMonitoringMessage(models.Model):
    """Connector 1 outbox; the order sender performs no Telegram network I/O."""
    sync = models.ForeignKey(SmartupOrderSync, on_delete=models.PROTECT)
    event = models.CharField(max_length=64)
    dedupe_key = models.CharField(max_length=64, unique=True)
    text = models.TextField()
    pending = models.BooleanField(default=True, db_index=True)
    lease_until = models.DateTimeField(null=True)
    token = models.UUIDField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True)

class SmartupValidationOutcome(models.Model):
    """Terminal pre-write cancellation evidence and delivery state; one per order."""
    order = models.OneToOneField('orders.Order', on_delete=models.PROTECT)
    sync = models.ForeignKey(SmartupOrderSync, on_delete=models.PROTECT)
    error_code = models.CharField(max_length=64)
    evidence = models.JSONField(default=dict)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    notification_state = models.CharField(max_length=16, default='PENDING', db_index=True)
    attempted_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)
    cleanup_done = models.BooleanField(default=False)
    cleanup_after = models.DateTimeField(null=True)
