from rest_framework import serializers
from .models import Customer


class CustomerSerializer(serializers.ModelSerializer):
    assigned_store = serializers.SerializerMethodField()
    def get_assigned_store(self,obj):
        from stores.models import Store
        store=Store.objects.filter(store_code=obj.store_code,is_active=True).first()
        if not store:return None
        return {'id':store.pk,'store_code':store.store_code,'name':store.store_name,'phone':store.phone,'working_hours':store.working_hours}

    class Meta:
        model = Customer
        fields = [
            "id",
            "assigned_store",
            "sap_id",
            "full_name",
            "phone",
            "store_name",
            "store_code",
            "region",
            "telegram_id",
        ]
