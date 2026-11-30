from core.currency import default_currency
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator

class OfflinePurchase(models.Model):
    currency = models.CharField(max_length=3,default=default_currency,editable=False)
    customer = models.ForeignKey('customers.Customer', on_delete=models.PROTECT, related_name='offline_purchases')
    store = models.ForeignKey('stores.Store', null=True, on_delete=models.SET_NULL)
    source = models.CharField(max_length=64)
    external_id = models.CharField(max_length=160)
    store_code = models.CharField(max_length=20)
    store_name = models.CharField(max_length=255)
    purchased_at = models.DateTimeField()
    total_amount = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    discount_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    final_amount = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    payload_hash = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-purchased_at', '-id']
        constraints = [models.UniqueConstraint(fields=['source','external_id'],name='offline_source_document_unique')]
        indexes = [models.Index(fields=['customer','-purchased_at','-id'],name='offline_customer_recent'),models.Index(fields=['store','-purchased_at'],name='offline_store_recent')]
        verbose_name = 'Savdo do‘konidan xarid'
        verbose_name_plural = 'Savdo do‘konidan xaridlar'

class OfflinePurchaseItem(models.Model):
    offline_purchase = models.ForeignKey(OfflinePurchase,on_delete=models.CASCADE,related_name='items')
    product = models.ForeignKey('products.Product',null=True,blank=True,on_delete=models.SET_NULL)
    product_sap_id = models.CharField(max_length=100,db_index=True)
    product_name = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=14,decimal_places=3,validators=[MinValueValidator(Decimal('0.001'))])
    unit_price = models.DecimalField(max_digits=18,decimal_places=6,validators=[MinValueValidator(0)])
    line_total = models.DecimalField(max_digits=18,decimal_places=2,validators=[MinValueValidator(0)])
    discount_amount = models.DecimalField(max_digits=18,decimal_places=2,null=True,blank=True,validators=[MinValueValidator(0)])
    class Meta:
        ordering=['id']
        indexes=[models.Index(fields=['offline_purchase','product'],name='offline_purchase_product')]
