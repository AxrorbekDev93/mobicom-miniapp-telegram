import secrets

from django.db import models

from customers.models import Customer


class MobileSession(models.Model):
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name="mobile_sessions",
    )
    token = models.CharField(max_length=64, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    @staticmethod
    def generate_token():
        return secrets.token_hex(32)

    def __str__(self):
        return f"{self.customer_id} - {self.token[:8]}"


class MobileOTP(models.Model):
    phone = models.CharField(max_length=32, db_index=True)
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    is_used = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.phone} - {self.created_at}"
