from django.core.exceptions import ValidationError
from .query import EvidenceQuery
from .source import EvidenceNotFound, parse_json, read, record as evidence_record


def order_detail(pk):
    # Amounts and quantities remain captured evidence. Only immutable order.currency
    # is joined by EvidenceQuery to determine their original accounting unit.
    query = EvidenceQuery(record_id=pk)
    rows = query.fetch('SELECT * FROM filtered')
    if not rows:
        raise EvidenceNotFound(pk)
    facts = rows[0]
    record = evidence_record(facts)
    archives = read('archive', facts['archive_id']) if facts['archive_id'] else []
    archive = archives[0] if archives else None
    corrections = read('corrections', pk)
    events = read('events', pk)
    contract = parse_json(facts['contract'])
    contract = contract if isinstance(contract, dict) else {}
    raw_sent = contract.get('lines', [])
    raw_sent = raw_sent if isinstance(raw_sent, list) else []
    sent = [dict(sku=r.get('code'), name=r.get('product_name'), requested=r.get('requested_qty'),
                 sent=r.get('sent_qty'), unit_price=r.get('sent_unit_price'), discount=r.get('sent_discount_total'),
                 spent=r.get('cashback_share'), provisional=r.get('provisional_earned')) for r in raw_sent if isinstance(r,dict)]
    identities = {str(r.get('smartup_product_id')):r for r in raw_sent if isinstance(r,dict)}
    final = []
    if archive:
        for r in archive.products if isinstance(archive.products,list) else []:
            if not isinstance(r,dict):continue
            original = identities.get(str(r.get('product_id')), {})
            final.append(dict(sku=r.get('code') or original.get('code'), product_id=r.get('product_id'),
                name=r.get('name') or original.get('product_name'), qty=r.get(archive.quantity_policy),
                price=r.get('price'), margin=r.get('margin'), margin_kind=r.get('margin_kind')))
    retained_spent = 0 if facts['cancelled'] else None
    # Combined Smartup discount cannot reveal cashback vs promotion attribution.
    # Only an explicitly captured retained-spent value is displayed.
    for evidence in [e.data for e in events]+[c.reason for c in corrections]:
        if isinstance(evidence,dict) and 'retained_cashback_spent' in evidence:
            retained_spent=evidence['retained_cashback_spent']
    from core.currency import convert,price_value
    source_currency=facts.get('mobicom_currency')
    known_currency=source_currency in ('UZS','USD')
    def projected(value,unit=False):
        try:return price_value(value,source_currency) if unit else convert(value,source_currency)
        except (ValidationError,ValueError,TypeError):return None

    for row in sent:
        for field in ('unit_price','discount','spent','provisional'):
            if row[field] is not None:
                row[field]=projected(row[field],field=='unit_price') if known_currency else None
    for row in final:
        if row['price'] is not None:row['price']=projected(row['price'],True) if known_currency else None
        if row.get('margin_kind')=='A' and row.get('margin') is not None:row['margin']=projected(row['margin'],True) if known_currency else None
    if retained_spent is not None:retained_spent=projected(retained_spent) if known_currency else None
    for correction in corrections:
        if correction.refund_amount is not None:correction.refund_amount=projected(correction.refund_amount) if known_currency else None
    facts.update(record=record, contract=contract, archive=archive, corrections=corrections,
                 events=events, sent_lines=sent, final_lines=final, retained_spent=retained_spent,
                 changes=query.fetch('SELECT l.* FROM lines l JOIN filtered f ON f.id=l.rid WHERE f.complete=1 ORDER BY change_type,sku,pid'))
    return facts
