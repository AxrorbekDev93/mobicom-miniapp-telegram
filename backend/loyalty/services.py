from decimal import Decimal, ROUND_HALF_UP, ROUND_DOWN
from django.db import transaction
from django.db.models import Q, Sum
from django.conf import settings
from django.utils import timezone
from .models import CashbackPolicy,LoyaltyAccount,LoyaltyLedger,LoyaltySettings,OrderCashback
from core.currency import convert, default_currency, ledger_amount, refresh_config

SMARTUP_PARTIAL_REFUND_SAFE = True
ZERO=Decimal('0.00')
def money(value):return Decimal(str(value)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
def settings_limit():
    return LoyaltySettings.objects.filter(pk=1).values_list('redemption_limit',flat=True).first() or ZERO

def policy_map(product_ids):
    now=timezone.now()
    rules=CashbackPolicy.objects.filter(product_id__in=product_ids,is_active=True).filter(Q(valid_from__isnull=True)|Q(valid_from__lte=now)).filter(Q(valid_to__isnull=True)|Q(valid_to__gt=now))
    return {(r.product_id,r.store_id):r for r in rules}

def policy_for(rules,product_id,store_id):return rules.get((product_id,store_id)) or rules.get((product_id,None))
def earning(base,rule):return money(base*rule.percent/100) if rule else ZERO

def quote(customer,items,rows,use_cashback=False,*,reserved_order=None):
    use_cashback = use_cashback is True
    # Existing product discounts and first-purchase discount have already been applied.
    account=LoyaltyAccount.objects.filter(customer=customer).first()
    if account and account.currency != default_currency():
        raise ValueError('WALLET_CURRENCY_MISMATCH')
    balance=account.balance if account and account.status=='active' else ZERO
    if reserved_order is not None:
        if reserved_order.customer_id != customer.pk or reserved_order.status != 'new':
            raise ValueError('INVALID_RESERVED_ORDER')
        if account and account.status=='active':
            entries=LoyaltyLedger.objects.filter(order=reserved_order,account=account,kind='SPEND',reversal__isnull=True)
            balance+=sum((remaining_redemption(e) for e in entries),ZERO)
    limit=settings_limit()
    before=sum((money(row['line_total']) for row in rows),ZERO)
    minimum = money('0.01' if default_currency() == 'USD' else getattr(settings, 'CASHBACK_MIN_PAYABLE', '1'))
    if not minimum.is_finite() or minimum <= ZERO:
        raise ValueError('INVALID_MINIMUM_PAYABLE')
    spend=min(balance,limit,max(ZERO,before-minimum)) if use_cashback else ZERO
    rules=policy_map([i.product_id for i in items])
    total=ZERO;allocated=ZERO;item_snapshots=[]
    ordered=sorted(zip(items,rows),key=lambda pair:(pair[0].product.sap_id,pair[0].store_id,pair[0].source_type,pair[0].pk))
    for index,(item,row) in enumerate(ordered):
        line=money(row['line_total'])
        # Allocate redemption exactly, so earn is only on money actually paid.
        redeemed=(spend-allocated if index==len(rows)-1 else (spend*line/before).quantize(Decimal('.01'),rounding=ROUND_DOWN)) if before else ZERO
        allocated+=redeemed
        rule=policy_for(rules,item.product_id,item.store_id)
        earned=earning(line-redeemed,rule);total+=earned
        row['cashback']={'percent':str(rule.percent) if rule else '0.00','amount':str(earned),'eligible_amount':str(line-redeemed),'redemption':str(redeemed)}
        item_snapshots.append({'product_sap_id':item.product.sap_id,'store_code':item.store.store_code,'source_type':item.source_type,'quantity':item.quantity,'unit_price':str(row['pricing']['final_price']),'cashback_percent':row['cashback']['percent'],'cashback_earned':str(earned),'cashback_spent':str(redeemed),'eligible_amount':str(line-redeemed),'policy_id':rule.pk if rule else None})
    return {'currency':default_currency(),'use_cashback':bool(use_cashback),'balance':str(balance),'redemption_limit':str(limit),'cashback_spent':str(spend),'amount_before_cashback':str(before),'final_payable':str(before-spend),'cashback_to_earn':str(total),'items':item_snapshots}

@transaction.atomic
def post_entry(account,kind,amount,reference,*,order=None,description='',reversal_of=None,currency=None):
    from customers.models import Customer
    Customer.objects.select_for_update().get(pk=account.customer_id)
    from orders.models import Order
    if order and reference.startswith('smartup-') and Order.objects.filter(pk=order.pk, smartup_restore_hold=True).exists():
        raise ValueError('ORDER_RESTORE_HOLD')
    account=LoyaltyAccount.objects.select_for_update().get(pk=account.pk)
    if account.currency != refresh_config().base_currency:
        raise ValueError('WALLET_CURRENCY_MISMATCH')
    source_amount=money(amount)
    source_currency=currency or (order.currency if order else account.currency)
    if not source_amount.is_finite() or kind not in ['EARN','SPEND','ADJUSTMENT','REVERSAL']:raise ValueError('INVALID_LEDGER_ENTRY')
    if (kind=='EARN' and source_amount<=0) or (kind=='SPEND' and source_amount>=0):raise ValueError('INVALID_LEDGER_SIGN')
    previous=LoyaltyLedger.objects.filter(reference=reference).first()
    if previous:
        prior_amount = previous.source_amount if previous.source_amount is not None else previous.amount
        prior_currency = previous.source_currency or previous.currency
        if previous.account_id!=account.pk or prior_amount!=source_amount or prior_currency!=source_currency or previous.kind!=kind or previous.order_id!=(order.pk if order else None):raise ValueError('LEDGER_IDEMPOTENCY_CONFLICT')
        return previous
    amount=convert(source_amount,source_currency,account.currency)
    if source_amount==0 and not (kind == 'REVERSAL' and reversal_of is not None):raise ValueError('ZERO_LEDGER_AMOUNT')
    if account.balance+amount<0:raise ValueError('INSUFFICIENT_CASHBACK')
    entry=LoyaltyLedger.objects.create(account=account,currency=account.currency,source_currency=source_currency,source_amount=source_amount,kind=kind,amount=amount,reference=reference,order=order,description=description,reversal_of=reversal_of,balance_before=account.balance,balance_after=account.balance+amount)
    account.balance+=amount;account.save(update_fields=['balance','updated_at'])
    return entry

@transaction.atomic
def reverse_entry(entry,description='Bekor qilish'):
    if entry.reference.startswith('manual:'):
        raise ValueError('MANUAL_REVERSAL_REQUIRES_AUDIT')
    from customers.models import Customer
    Customer.objects.select_for_update().get(pk=entry.account.customer_id)
    previous = LoyaltyLedger.objects.filter(reversal_of=entry).first()
    if previous:
        return previous
    account = LoyaltyAccount.objects.get(pk=entry.account_id)
    amount = -ledger_amount(entry, account.currency)
    if entry.kind == 'SPEND':
        amount = remaining_redemption(entry, currency=account.currency)
        if amount == ZERO:
            return None  # Already fully refunded by persistent Smartup entries.
    return post_entry(account,'REVERSAL',amount,'reverse:'+str(entry.pk),order=entry.order,description=description,reversal_of=entry,currency=account.currency)


def remaining_redemption(entry, *, currency=None):
    target = currency or entry.currency
    refunds = LoyaltyLedger.objects.filter(order_id=entry.order_id, account_id=entry.account_id,
        kind='ADJUSTMENT', reference__startswith='smartup-refund:')
    # Source amounts retain the exact old-order refund contract for Smartup.
    if target == entry.currency:
        refunded = sum((money(e.source_amount) if e.source_amount is not None and e.source_currency == target
                        else convert(e.amount,e.currency,target) for e in refunds), ZERO)
        return max(ZERO, -entry.amount-refunded)
    refunded = sum((ledger_amount(e,target) for e in refunds),ZERO)
    return max(ZERO, -ledger_amount(entry,target)-refunded)

@transaction.atomic
def commit_order(order,snapshot):
    amount=money(snapshot['cashback_spent'])
    minimum = '0.01' if order.currency == 'USD' else getattr(settings, 'CASHBACK_MIN_PAYABLE', '1')
    if amount and money(snapshot['final_payable']) < money(minimum):
        raise ValueError('CASHBACK_MINIMUM_PAYABLE')
    # Freeze the production calculator's result, never recompute policy later.
    snapshot = dict(snapshot)
    rows = [dict(row) for row in snapshot.get('items', [])]
    originals = list(order.items.order_by('pk'))
    unused = {item.pk: item for item in originals}
    for row in rows:
        matches = [item for item in unused.values()
                   if str(item.product_sap_id) == str(row['product_sap_id'])
                   and str(item.store_code) == str(row['store_code'])
                   and item.source_type == row['source_type']
                   and Decimal(str(item.quantity)) == Decimal(str(row['quantity']))]
        if len(matches) != 1:
            raise ValueError('EARN_ALLOCATION_ITEM_MISMATCH')
        item = matches[0]
        row['order_item_id'] = item.pk
        row['cashback_eligible'] = Decimal(str(row.get('cashback_percent', 0))) > 0
        if money(row['cashback_earned']) < ZERO:
            raise ValueError('EARN_ALLOCATION_NEGATIVE')
        unused.pop(item.pk)
    if unused or sum((money(row['cashback_earned']) for row in rows), ZERO) != money(snapshot['cashback_to_earn']):
        raise ValueError('EARN_ALLOCATION_TOTAL_MISMATCH')
    snapshot.update(items=rows, earned_calculation_version='archive-earn-v1',
                    earned_calculation_source='loyalty.quote', earned_state='pending')
    OrderCashback.objects.create(order=order,snapshot=snapshot)
    if amount:
        account=LoyaltyAccount.objects.get(customer_id=order.customer_id)
        post_entry(account,'SPEND',-amount,f'order:{order.pk}:spend',order=order,description='Buyurtmada ishlatildi')

def cancellation_entries(order):
    return list(LoyaltyLedger.objects.filter(
        order=order, kind__in=['SPEND', 'EARN'], reversal__isnull=True
    ).select_related('account').order_by('id'))


def validate_cancellation(order):
    entries = cancellation_entries(order)
    if entries:
        account = LoyaltyAccount.objects.get(pk=entries[0].account_id)
        balance = account.balance
        if balance - sum((-remaining_redemption(entry,currency=account.currency) if entry.kind == 'SPEND' else ledger_amount(entry,account.currency) for entry in entries), ZERO) < 0:
            raise ValueError('CASHBACK_ALREADY_SPENT: Keshbek ishlatilgan. Bekor qilishdan oldin hisobni solishtiring.')
    return entries


@transaction.atomic
def settle_order(order):
    from customers.models import Customer
    from orders.models import Order
    # Same lock order as checkout/status updates. Always re-read the persisted status.
    Customer.objects.select_for_update().get(pk=order.customer_id)
    order = Order.objects.select_for_update().get(pk=order.pk)
    record = OrderCashback.objects.filter(order=order).first()
    if not record:
        return
    if order.status in (Order.STATUS_CONFIRMED, Order.STATUS_COMPLETED):
        # New credit is exclusively performed by the Archive correction consumer.
        # Legacy records are deliberately not backfilled or credited on status changes.
        return
    elif order.status == Order.STATUS_CANCELLED:
        record.snapshot = dict(record.snapshot, earned_state='cancelled')
        record.save(update_fields=['snapshot'])
        entries = validate_cancellation(order)
        # Refund this order's redemption before withdrawing its earnings.
        for entry in sorted(entries, key=lambda entry: entry.kind != 'SPEND'):
            reverse_entry(entry)


def order_cashback_state(order, snapshot):
    earn = LoyaltyLedger.objects.filter(order=order, kind='EARN').first()
    if earn:
        return 'reversed' if LoyaltyLedger.objects.filter(reversal_of=earn).exists() else 'credited'
    if money(snapshot.get('cashback_to_earn', 0)) <= ZERO:
        return 'none'
    return 'reversed' if order.status == order.STATUS_CANCELLED else 'pending'
