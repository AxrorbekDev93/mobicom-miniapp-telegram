from django.db import models



class MiniAppSession(models.Model):
    last_engagement_at = models.DateTimeField(null=True, blank=True)
    branch_code = models.CharField(max_length=20, null=True, blank=True)
    branch_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    session_id = models.CharField(max_length=128, unique=True, db_index=True)

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="miniapp_sessions",
    )
    telegram_id = models.BigIntegerField(null=True, blank=True, db_index=True)

    started_at = models.DateTimeField(db_index=True)
    last_seen_at = models.DateTimeField(db_index=True)
    duration_seconds = models.PositiveIntegerField(default=0)

    events_count = models.PositiveIntegerField(default=0)
    product_views_count = models.PositiveIntegerField(default=0)
    add_to_cart_count = models.PositiveIntegerField(default=0)
    order_created_count = models.PositiveIntegerField(default=0)

    last_path = models.CharField(max_length=255, blank=True, default="")
    last_event_type = models.CharField(max_length=32, blank=True, default="")

    is_converted = models.BooleanField(default=False, db_index=True)
    first_order_number = models.CharField(max_length=64, blank=True, default="", db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_seen_at"]
        indexes = [
            models.Index(fields=["started_at"]),
            models.Index(fields=["last_seen_at"]),
            models.Index(fields=["customer", "started_at"]),
            models.Index(fields=["telegram_id", "started_at"]),
            models.Index(fields=["is_converted", "started_at"]),
        ]

    def __str__(self):
        customer_part = self.customer.full_name if self.customer else (self.telegram_id or "unknown")
        return f"{self.session_id} | {customer_part} | {self.duration_seconds}s"



class MiniAppEvent(models.Model):
    occurred_at = models.DateTimeField(null=True, blank=True)
    branch_code = models.CharField(max_length=20, null=True, blank=True)
    branch_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    category_path = models.JSONField(default=list, blank=True, db_default=[])
    category_labels = models.JSONField(default=dict, blank=True, db_default={})
    category_context_id = models.PositiveBigIntegerField(null=True, blank=True)
    product_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    active_ms = models.PositiveIntegerField(default=0, db_default=0)

    feed_banner = models.ForeignKey("products.ProductFeedBanner", null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    feed_after = models.PositiveIntegerField(null=True, blank=True)

    promotion = models.ForeignKey("tracking.EntryPromotion", null=True, blank=True, on_delete=models.PROTECT, related_name="entry_events")
    EVENT_MINIAPP_OPEN = "miniapp_open"
    EVENT_HEARTBEAT = "heartbeat"
    EVENT_PRODUCT_VIEW = "product_view"
    EVENT_ADD_TO_CART = "add_to_cart"
    EVENT_ORDER_CREATED = "order_created"
    EVENT_SHORTCUT_CLICK = "shortcut_click"

    EVENT_CHOICES = [
        ("collection_view", "Collection View"),
        ("category_view", "Category View"), ("checkout_started", "Checkout Started"), ("engagement", "Active Engagement"),
        ("feed_banner_impression", "Feed banner impression"),
        ("feed_banner_click", "Feed banner click"),
        (EVENT_MINIAPP_OPEN, "Mini App Open"),
        (EVENT_HEARTBEAT, "Heartbeat"),
        (EVENT_PRODUCT_VIEW, "Product View"),
        (EVENT_ADD_TO_CART, "Add To Cart"),
        (EVENT_ORDER_CREATED, "Order Created"),
        (EVENT_SHORTCUT_CLICK, "Shortcut Click"),
        *[("entry_promotion_" + kind, "Entry promotion " + kind) for kind in ["claim", "impression", "click", "close", "product_view", "add_to_cart"]],
    ]

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="miniapp_events",
    )
    miniapp_session = models.ForeignKey(
        "tracking.MiniAppSession",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="events",
    )
    telegram_id = models.BigIntegerField(null=True, blank=True, db_index=True)
    session_id = models.CharField(max_length=128, blank=True, default="", db_index=True)

    event_type = models.CharField(max_length=32, choices=EVENT_CHOICES, db_index=True)
    path = models.CharField(max_length=255, blank=True, default="")
    product_sap_id = models.CharField(max_length=100, blank=True, default="", db_index=True)
    order_number = models.CharField(max_length=64, blank=True, default="", db_index=True)

    meta = models.JSONField(default=dict, blank=True)

    schema_version = models.PositiveSmallIntegerField(default=1, db_default=1, editable=False)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["feed_banner","customer","session_id","event_type","feed_after"], condition=models.Q(feed_banner__isnull=False), name="feed_event_once"), models.UniqueConstraint(fields=["promotion", "customer", "session_id", "event_type", "product_sap_id"], condition=models.Q(promotion__isnull=False, event_type__in=["entry_promotion_claim", "entry_promotion_impression", "entry_promotion_click", "entry_promotion_close", "entry_promotion_product_view"]), name="entry_behavior_once")]
        indexes = [
            models.Index(fields=["schema_version", "occurred_at"], name="analytics_v3_time"),
            models.Index(fields=["customer", "schema_version", "occurred_at"], name="analytics_customer_history"),
            models.Index(fields=["branch_code", "occurred_at"], name="analytics_branch_time"),
            models.Index(fields=["miniapp_session", "occurred_at", "id"], name="analytics_session_seq"),
            models.Index(fields=["promotion", "customer", "event_type", "created_at"], name="entry_user_day_lookup"),
            models.Index(fields=["promotion", "event_type", "created_at"], name="entry_event_lookup"),
            models.Index(fields=["event_type", "created_at"]),
            models.Index(fields=["customer", "created_at"]),
            models.Index(fields=["session_id", "created_at"]),
        ]

    def __str__(self):
        customer_part = self.customer.full_name if self.customer else (self.telegram_id or "unknown")
        return f"{self.event_type} | {customer_part} | {self.created_at:%Y-%m-%d %H:%M:%S}"

from .entry_models import EntryPromotion, CartPromotionAllocation, OrderPromotionAllocation


class AnalyticsReceipt(models.Model):
    """Replay protection. Legacy events without IDs cannot be exactly deduplicated."""
    customer = models.ForeignKey("customers.Customer", on_delete=models.CASCADE)
    client_event_id = models.UUIDField()
    event = models.OneToOneField(MiniAppEvent, on_delete=models.CASCADE)
    payload_hash = models.CharField(max_length=64)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "client_event_id"], name="analytics_customer_event_once")]


class AnalyticsOrderLink(models.Model):
    customer_branch_code = models.CharField(max_length=20, null=True, blank=True)
    customer_branch_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    schema_version = models.PositiveSmallIntegerField(default=1, db_default=1)
    """Created only by the authenticated Mini App order endpoint, never telemetry."""
    order = models.OneToOneField("orders.Order", on_delete=models.PROTECT)
    session = models.ForeignKey(MiniAppSession, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

class AnalyticsCoverage(models.Model):
    """Operational activation ledger. No fabricated historical backfill."""
    metric = models.CharField(max_length=64, unique=True)
    available_from = models.DateTimeField()
    rule_version = models.CharField(max_length=32, default='2.0')


class AnalyticsOwnerLock(models.Model):
    """Dedicated telemetry lock; does not hold the checkout Customer row lock."""
    customer = models.OneToOneField("customers.Customer", on_delete=models.CASCADE)


class AnalyticsSaleLine(models.Model):
    """Immutable dimension/allocation snapshot. Status remains authoritative on Order."""
    link = models.ForeignKey(AnalyticsOrderLink, on_delete=models.CASCADE, related_name="lines")
    order_item = models.OneToOneField("orders.OrderItem", on_delete=models.CASCADE)
    sap_id = models.CharField(max_length=100)
    product_name = models.CharField(max_length=255)
    branch_code = models.CharField(max_length=20)
    branch_name = models.CharField(max_length=255)
    stock_source = models.CharField(max_length=20, blank=True)
    category_path = models.JSONField(default=list)
    category_labels = models.JSONField(default=dict)
    quantity = models.PositiveIntegerField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    class Meta:
        indexes = [models.Index(fields=["branch_code", "link"], name="analytics_line_branch"),
                   models.Index(fields=["sap_id", "link"], name="analytics_line_sap")]

from .operational_models import CheckoutFailure

from .assistant_models import AssistantConversation,AssistantTurn,AssistantRecommendation,AssistantSaleAttribution,AssistantFAQ
