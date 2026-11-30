"""Validate user-provided historical cashback rates against immutable entries."""
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.exceptions import ValidationError
from django.utils import timezone
from core.currency import decimal, money


def read_plan(path):
    raw = Path(path).read_bytes()
    if len(raw) > 5_000_000:
        raise ValidationError('Kurs fayli juda katta.')
    data = json.loads(raw)
    if data.get('version') != 1 or not isinstance(data.get('entries'),list) or not data['entries']:
        raise ValidationError('Cashback kurslari formati noto‘g‘ri.')
    fingerprint = hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    return data,fingerprint


def prepare_plan(data,wallets):
    from .models import LoyaltyLedger
    entries = list(LoyaltyLedger.objects.select_related('account__customer','order').order_by('id'))
    by_id = {entry.pk:entry for entry in entries}
    supplied = {}
    for row in data['entries']:
        key = row['ledger_id']
        if not isinstance(key,int) or isinstance(key,bool) or key in supplied or key not in by_id:
            raise ValidationError('Kurs qatori takrorlangan yoki bazadan topilmadi.')
        entry = by_id[key]
        if (entry.currency != 'UZS' or entry.reference != row['reference'] or entry.amount != decimal(row['amount_uzs'])
                or entry.account.customer.sap_id != row['sap_id']
                or (entry.order.order_number if entry.order else None) != row['order_number']):
            raise ValidationError(f'{key}: kurs qatori asl cashbackga mos kelmadi.')
        rate = decimal(row['usd_uzs_rate'])
        if rate <= 0 or rate != rate.quantize(Decimal('.000001')):
            raise ValidationError(f'{key}: kurs musbat va ko‘pi bilan 6 kasr xonali bo‘lsin.')
        if date.fromisoformat(row['rate_date']) > timezone.localdate():
            raise ValidationError(f'{key}: kurs sanasi kelajakda bo‘lishi mumkin emas.')
        supplied[key] = rate
    grouped = defaultdict(list)
    for entry in entries:
        grouped[entry.account_id].append(entry)
    projections,totals,excluded = [],{},[]
    for wallet in wallets:
        rows = grouped[wallet['pk']]
        missing = [entry for entry in rows if entry.pk not in supplied]
        if missing:
            # A closed manual test pair has no remaining money to convert. Keep
            # both original operations intact and omit them from the rated plan.
            if (wallet['balance'] != 0 or any(entry.pk in supplied for entry in rows)
                    or any(entry.kind != 'ADJUSTMENT' or not entry.reference.startswith('manual:') for entry in rows)
                    or sum((entry.amount for entry in rows),Decimal(0)) != 0):
                raise ValidationError('Kurs yetishmaydi. Ledger ID: '+','.join(str(entry.pk) for entry in missing))
            excluded.append({'account_id':wallet['pk'],'ledger_ids':[entry.pk for entry in rows],
                             'reason':'closed_zero_net_manual_operations; original UZS history retained'})
            totals[wallet['pk']] = Decimal('0.00')
            continue
        balance = Decimal('0.00')
        for entry in rows:
            amount = money(entry.amount/supplied[entry.pk])
            after = balance+amount
            if after < 0:
                raise ValidationError(f'{entry.pk}: tarixiy USD balans manfiy chiqdi; operatsiyalarni tekshiring.')
            projections.append({'ledger_id':entry.pk,'usd_uzs_rate':supplied[entry.pk],
                                'source_amount':entry.amount,'amount_usd':amount,
                                'balance_before_usd':balance,'balance_after_usd':after,
                                'source_evidence':str(data.get('source_evidence','user historical cashback rates'))[:250]})
            balance = after
        totals[wallet['pk']] = balance
    return {'projections':projections,'totals':totals,'excluded':excluded}
