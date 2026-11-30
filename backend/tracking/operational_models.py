"""Append-only observations of authenticated shopping failures."""
from django.db import models

class CheckoutFailure(models.Model):
    customer=models.ForeignKey('customers.Customer',null=True,blank=True,on_delete=models.SET_NULL)
    branch_code=models.CharField(max_length=20,blank=True,default='')
    path=models.CharField(max_length=64)
    code=models.CharField(max_length=64)
    http_status=models.PositiveSmallIntegerField()
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=['-created_at','-pk']
        indexes=[models.Index(fields=['branch_code','created_at'],name='tracking_failure_branch_time'),models.Index(fields=['code','created_at'],name='tracking_failure_code_time')]
