from rest_framework.views import APIView
from rest_framework.response import Response
from customers.models import Customer
from .models import LoyaltyAccount
from core.currency import default_currency, ledger_amount, ledger_balances
from .services import settings_limit
from .statistics import ledger_statistics, historical_percent
class LoyaltyAPIView(APIView):
    def get(self,request):
        customer=Customer.objects.filter(telegram_id=getattr(request,'telegram_id',None),is_active=True).first()
        if not customer:return Response({'detail':'AUTH_REQUIRED'},status=403)
        account=LoyaltyAccount.objects.filter(customer=customer).first()
        if not account:return Response({'detail':'LOYALTY_ACCOUNT_NOT_READY'},status=503)
        if account.currency != default_currency():return Response({'detail':'WALLET_CURRENCY_MISMATCH'},status=503)
        try:page=max(1,int(request.query_params.get('page',1)))
        except (ValueError,TypeError):return Response({'detail':'INVALID_PAGE'},status=400)
        entries=account.entries.select_related('order__cashback_record','currency_conversion').all();size=50
        return Response({'currency':default_currency(),'account_id':str(account.identifier),'balance':str(account.balance),'available_balance':str(account.balance if account.status=='active' else 0),'status':account.status,'redemption_limit':str(settings_limit()),'statistics':ledger_statistics(account),'history':{'page':page,'page_size':size,'total':entries.count(),'items':[{'id':e.pk,'type':e.kind,'amount':str(ledger_amount(e)),'balance_before':str(ledger_balances(e)[0]),'balance_after':str(ledger_balances(e)[1]),'original_currency':e.currency,'original_amount':str(e.amount),'order_number':e.order.order_number if e.order else None,'cashback_percent':historical_percent(e),'description':e.description,'created_at':e.created_at} for e in entries[(page-1)*size:page*size]]}})
