from django.db import models


class CustomerHistoryIdentity(models.Model):
    customer = models.OneToOneField('customers.Customer', on_delete=models.CASCADE, related_name='verified_history_identity')
    smartup_id = models.CharField(max_length=100, db_index=True)
    profile_fingerprint = models.CharField(max_length=64)
    evidence = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)
    verified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Tasdiqlangan xarid tarixi bog‘lanishi'
        verbose_name_plural = 'Tasdiqlangan xarid tarixi bog‘lanishlari'
