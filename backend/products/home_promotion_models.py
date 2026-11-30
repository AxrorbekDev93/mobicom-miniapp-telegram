from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class HomePromotionSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    enabled = models.BooleanField("Mini appda yangi aksiya karuselini ko‘rsatish", default=False)

    class Meta:
        verbose_name = "Bosh ekran aksiyalari"
        verbose_name_plural = "Bosh ekran aksiyalari"
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="home_promotions_singleton")]

    def __str__(self):
        return "Bosh ekran aksiyalari"


class HomePromotion(models.Model):
    FIRST_PURCHASES = "first_purchases"
    CAMPAIGN = "campaign"
    settings = models.ForeignKey(HomePromotionSettings, on_delete=models.CASCADE, related_name="cards")
    kind = models.CharField("Karta turi", max_length=20, choices=[
        (FIRST_PURCHASES, "Birinchi uchta xarid"), (CAMPAIGN, "Taymerli aksiya"),
    ])
    title = models.CharField("Aksiya nomi", max_length=120)
    description = models.TextField("Ma’lumot tugmasidagi matn", blank=True, default="")
    sort_order = models.PositiveIntegerField("Tartib raqami", default=1, help_text="Kichik raqam birinchi chiqadi. Bir xil raqamda avval yaratilgan karta chiqadi.")
    is_active = models.BooleanField("Faol", default=False)
    starts_at = models.DateTimeField("Boshlanish vaqti", null=True, blank=True, help_text="Toshkent vaqti. Boshlanguncha taymer shu vaqtgacha sanaydi.")
    ends_at = models.DateTimeField("Tugash vaqti", null=True, blank=True, help_text="Toshkent vaqti. Aksiya boshlangach taymer shu vaqtgacha sanaydi.")
    show_countdown = models.BooleanField("Taymerni ko‘rsatish", default=True)

    class Meta:
        ordering = ("sort_order", "id")
        verbose_name = "Aksiya kartasi"
        verbose_name_plural = "Aksiya kartalari"
        constraints = [models.UniqueConstraint(fields=["settings"], condition=models.Q(kind="first_purchases"), name="one_first_purchases_home_card")]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.kind == self.CAMPAIGN and self.is_active:
            if not self.starts_at or not self.ends_at:
                raise ValidationError("Faol taymerli aksiya uchun boshlanish va tugash vaqtini kiriting.")
        if self.starts_at and self.ends_at and self.starts_at >= self.ends_at:
            raise ValidationError({"ends_at": "Tugash vaqti boshlanish vaqtidan keyin bo‘lishi kerak."})

    def phase(self, now=None):
        now = now or timezone.now()
        if not self.starts_at or not self.ends_at or self.starts_at >= self.ends_at:
            return "unconfigured"
        if now < self.starts_at:
            return "upcoming"
        return "active" if now < self.ends_at else "ended"
