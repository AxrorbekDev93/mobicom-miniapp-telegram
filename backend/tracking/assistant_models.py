import uuid
from django.db import models

class AssistantConversation(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    customer=models.ForeignKey('customers.Customer',on_delete=models.PROTECT)
    branch_code=models.CharField(max_length=20)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name_plural='AI suhbatlar'

class AssistantTurn(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    request_id=models.UUIDField(unique=True)
    conversation=models.ForeignKey(AssistantConversation,on_delete=models.CASCADE,related_name='turns')
    question=models.CharField(max_length=500)
    answer=models.TextField()
    intent=models.JSONField(default=dict)
    created_at=models.DateTimeField(auto_now_add=True,db_index=True)

class AssistantRecommendation(models.Model):
    turn=models.ForeignKey(AssistantTurn,on_delete=models.CASCADE,related_name='recommendations')
    product=models.ForeignKey('products.Product',on_delete=models.PROTECT)
    sap_id=models.CharField(max_length=100)
    product_name=models.CharField(max_length=255)
    price=models.DecimalField(max_digits=18,decimal_places=6)
    currency=models.CharField(max_length=3,default='USD')
    position=models.PositiveSmallIntegerField()
    clicked_at=models.DateTimeField(null=True,blank=True,db_index=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['turn','product'],name='assistant_turn_product_unique')]

class AssistantSaleAttribution(models.Model):
    recommendation=models.ForeignKey(AssistantRecommendation,on_delete=models.PROTECT)
    order_item=models.OneToOneField('orders.OrderItem',on_delete=models.PROTECT)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        verbose_name_plural='AI tavsiyasidan keyingi xaridlar'

class AssistantFAQ(models.Model):
    title=models.CharField('Savol / mavzu',max_length=150)
    keywords=models.CharField('Kalit so‘zlar',max_length=500,help_text='Vergul bilan ajrating. Masalan: yetkazish, dostavka, доставка')
    answer=models.TextField('Tasdiqlangan javob',max_length=3000)
    active=models.BooleanField('Faol',default=True)
    priority=models.PositiveSmallIntegerField('Tartib',default=10)
    class Meta:
        ordering=['priority','id']
        verbose_name='AI savol-javobi'
        verbose_name_plural='AI savol-javoblari'
    def __str__(self):return self.title
