"""Read-only database projection of frozen evidence. No Order/OrderItem joins.

All metrics/rankings aggregate in SQL. Only a 50-row page reaches Python.
JSON dialect differences are isolated here; numeric math is NUMERIC on PostgreSQL.
"""
from datetime import datetime, time, timedelta
from django.db import connection
from django.utils import timezone

REFUNDS = "'PRODUCT_REMOVED','QUANTITY_REDUCED','CASHBACK_DISCOUNT_REMOVED','ORDER_CANCELLED','CASHBACK_REFUND'"


class EvidenceQuery:
    def __init__(self, filters=None, record_id=None):
        self.f = filters or {}
        self.record_id = record_id
        self.pg = connection.vendor == 'postgresql'
        if connection.vendor not in ('postgresql', 'sqlite'):
            raise RuntimeError('Analytics supports PostgreSQL and SQLite only')
        self.params = []
        self.cte = self.build()

    def value(self, col, key):
        return f"({col}->>'{key}')" if self.pg else f"json_extract({col}, '$.{key}')"

    def array(self, col, key=None):
        expr = (f"({col}->'{key}')" if self.pg else f"json_extract({col}, '$.{key}')") if key else col
        kind = f'jsonb_typeof({expr})' if self.pg else f'json_type({expr})'
        return f"CASE WHEN {kind}='array' THEN {expr} ELSE " + ("'[]'::jsonb END" if self.pg else "'[]' END")

    def each(self, expression, alias):
        return f"jsonb_array_elements({expression}) AS {alias}(value)" if self.pg else f"json_each({expression}) AS {alias}"

    def number(self, expr):
        txt = f'CAST({expr} AS TEXT)'
        valid = f"{txt} ~ '^[0-9]+([.][0-9]+)?$'" if self.pg else f"length({txt})>0 AND {txt} NOT GLOB '*[^0-9.]*' AND {txt}<>'.' AND length({txt})-length(replace({txt},'.',''))<=1"
        return f'CASE WHEN {valid} THEN CAST({expr} AS NUMERIC) ELSE NULL END'

    def build(self):
        v, n = self.value, self.number
        conditions = ['(r.checked_at IS NOT NULL OR r.state=\'MANUAL_REVIEW\')']
        if self.record_id is not None:
            conditions = ['r.id=%s']; self.params.append(self.record_id)
        else:
            start = timezone.make_aware(datetime.combine(self.f['start'], time.min))
            end = timezone.make_aware(datetime.combine(self.f['end']+timedelta(days=1), time.min))
            # Match the driver's datetime representation (SQLite stores UTC-naive).
            conditions += ['((r.checked_at>=%s AND r.checked_at<%s) OR (r.checked_at IS NULL AND COALESCE(r.completed_at,s.created_at)>=%s AND COALESCE(r.completed_at,s.created_at)<%s))']
            self.params += [connection.ops.adapt_datetimefield_value(start), connection.ops.adapt_datetimefield_value(end)] * 2
        if self.f.get('cohort'):
            conditions = ["EXISTS(SELECT 1 FROM smartup_smartupordersync ds LEFT JOIN smartup_smartupordersync dp ON dp.id=ds.parent_id JOIN orders o ON o.id=COALESCE(ds.order_id,dp.order_id) WHERE ds.id=r.sync_id AND o.created_at>=%s AND o.created_at<%s)"]
            self.params = self.params[:2]
        for key, expr in [('store', v('r.contract','store_code')), ('customer',v('r.contract','customer_name'))]:
            if self.f.get(key):
                conditions.append(f"LOWER(COALESCE({expr},'')) LIKE %s ESCAPE '\\'")
                self.params.append('%'+connection.ops.prep_for_like_query(self.f[key].lower())+'%')
        if self.f.get('q'):
            conditions.append(f"(LOWER(COALESCE({v('r.contract','order_number')},'')) LIKE %s ESCAPE '\\' OR LOWER(r.deal_id) LIKE %s ESCAPE '\\')")
            self.params += ['%'+connection.ops.prep_for_like_query(self.f['q'].lower())+'%']*2
        sent_array=self.array('b.contract','lines');final_array=self.array('b.products')
        sent_pid=v('j.value','smartup_product_id'); sent_qty=n(v('j.value','sent_qty'))
        final_qty='CASE b.quantity_policy '+''.join(f"WHEN '{key}' THEN {n(v('j.value',key))} " for key in ['sold_quant','delivery_quant','return_quant'])+'ELSE NULL END'
        event_exists=lambda condition:f'EXISTS(SELECT 1 FROM smartup_smartupreconciliationevent e WHERE e.reconciliation_id=r.id AND {condition})'
        ready_events="e.event IN ('archived','reconciled')"
        has_lines=f"jsonb_typeof(r.contract->'lines')='array'" if self.pg else "json_type(r.contract,'$.lines')='array'"
        from core.currency import config
        cfg=config()
        def monetary(expression,currency='b.mobicom_currency'):
            if cfg.base_currency != 'USD':return expression
            # This literal is a validated Decimal from our frozen accounting rate.
            rate=format(cfg.legacy_usd_uzs_rate,'f')
            return f"CASE WHEN {currency}='UZS' THEN ({expression})/{rate} WHEN {currency}='USD' THEN ({expression}) ELSE NULL END"
        sql=f"""WITH scoped AS (
 SELECT r.*, COALESCE(NULLIF({v('r.contract','currency_code')},''),(SELECT o.currency FROM smartup_smartupordersync ds LEFT JOIN smartup_smartupordersync dp ON dp.id=ds.parent_id JOIN orders o ON o.id=COALESCE(ds.order_id,dp.order_id) WHERE ds.id=r.sync_id)) AS mobicom_currency, COALESCE(r.checked_at,r.completed_at,s.created_at) AS at,
 {event_exists("e.event IN ('cancelled','order_cancelled')")} AS cancelled,
 {event_exists("e.event='discount_changed'")} AS discount_changed,
 {event_exists("e.event='price_changed'")} AS price_changed,
 CASE WHEN {has_lines} THEN 1 ELSE 0 END AS has_lines,
 (SELECT a.id FROM smartup_smartuparchivesnapshot a WHERE a.sync_id=r.sync_id
    AND a.smartup_order_id=r.deal_id AND {event_exists(ready_events)}
    ORDER BY a.captured_at DESC,a.id DESC LIMIT 1) AS archive_id
 FROM smartup_smartupreconciliation r
 LEFT JOIN smartup_smartupsentsnapshot s ON s.sync_id=r.sync_id
 WHERE {' AND '.join(conditions)}
), base AS (
 SELECT b.*,a.products,a.quantity_policy,
 CASE WHEN {('jsonb_typeof(a.products)' if self.pg else 'json_type(a.products)')}='array' THEN 1 ELSE 0 END AS has_products,
 {v('b.contract','order_number')} AS order_number, {v('b.contract','customer_name')} AS customer_name,
 {v('b.contract','store_code')} AS store_code, {v('b.contract','store_name')} AS store_name,
 {monetary(n(v('b.contract','cashback_spent')))} AS spent,
 {monetary(n(v('b.contract','provisional_cashback_earned')))} AS provisional,
 {v('b.contract','earned_calculation_version')} AS earned_version
 FROM scoped b LEFT JOIN smartup_smartuparchivesnapshot a ON a.id=b.archive_id
), sent_rows AS (
 SELECT b.id AS rid, NULLIF({sent_pid},'') AS pid, {v('j.value','code')} AS sku,
 {v('j.value','product_name')} AS name, {sent_qty} AS qty,
 {n(v('j.value','requested_qty'))} AS requested
 FROM base b CROSS JOIN {self.each(sent_array,'j')}
), sent_valid AS (
 SELECT rid, MIN(CASE WHEN qty IS NOT NULL AND (qty=0 OR pid IS NOT NULL) THEN 1 ELSE 0 END) AS valid,
 CASE WHEN COUNT(requested)=COUNT(*) THEN SUM(requested) END AS requested_total
 FROM sent_rows GROUP BY rid
), sg AS (
 SELECT rid,pid,MIN(sku) AS sku,MIN(name) AS name,SUM(qty) AS sent,
 CASE WHEN COUNT(requested)=COUNT(*) THEN SUM(requested) END AS requested
 FROM sent_rows WHERE qty>0 AND pid IS NOT NULL GROUP BY rid,pid
), final_rows AS (
 SELECT b.id AS rid, NULLIF(CAST({v('j.value','product_id')} AS TEXT),'') AS pid,
 {v('j.value','code')} AS sku,{v('j.value','name')} AS name,{final_qty} AS qty
 FROM base b CROSS JOIN {self.each(final_array,'j')}
), final_valid AS (
 SELECT rid,MIN(CASE WHEN pid IS NOT NULL AND qty IS NOT NULL THEN 1 ELSE 0 END) AS valid
 FROM final_rows GROUP BY rid
), fg AS (
 SELECT rid,pid,MIN(sku) AS sku,MIN(name) AS name,SUM(qty) AS final
 FROM final_rows WHERE pid IS NOT NULL GROUP BY rid,pid
), keys AS (
 SELECT rid,pid FROM sg UNION SELECT rid,pid FROM fg
), line_values AS (
 SELECT k.rid,k.pid,COALESCE(s.sku,f.sku) AS sku,COALESCE(s.name,f.name) AS name,
 s.requested,COALESCE(s.sent,0) AS sent,
 CASE WHEN b.cancelled THEN 0 ELSE COALESCE(f.final,0) END AS final,
 CASE WHEN s.pid IS NULL THEN 1 ELSE 0 END AS new_product
 FROM keys k JOIN base b ON b.id=k.rid LEFT JOIN sg s ON s.rid=k.rid AND s.pid=k.pid
 LEFT JOIN fg f ON f.rid=k.rid AND f.pid=k.pid
), lines AS (
 SELECT l.*,CASE WHEN sent<final THEN sent ELSE final END AS retained,
 CASE WHEN sent>final THEN sent-final ELSE 0 END AS removed,
 CASE WHEN new_product=1 THEN final ELSE 0 END AS added,
 CASE WHEN new_product=0 AND final>sent THEN final-sent ELSE 0 END AS increased,
 CASE WHEN new_product=1 AND final>0 THEN 'added' WHEN sent>0 AND final=0 THEN 'removed'
      WHEN sent>final THEN 'reduced' WHEN final>sent THEN 'increased' ELSE 'unchanged' END AS change_type
 FROM line_values l
), totals AS (
 SELECT rid,SUM(sent) AS sent_qty,SUM(final) AS final_qty,SUM(retained) AS retained_qty,
 SUM(removed) AS removed_qty,SUM(added) AS added_qty,SUM(increased) AS increased_qty
 FROM lines GROUP BY rid
), money AS (
 SELECT c.reconciliation_id AS rid,
 SUM(CASE WHEN c.correction_type IN ({REFUNDS}) AND c.status='SUCCESS'
       AND c.loyalty_transaction_id IS NOT NULL AND c.loyalty_transaction_id<>'' THEN {monetary('c.refund_amount')} ELSE 0 END) AS refunded,
 SUM(CASE WHEN c.correction_type='CASHBACK_EARN' AND c.status='SUCCESS'
       AND c.loyalty_transaction_id IS NOT NULL AND c.loyalty_transaction_id<>'' THEN {monetary('c.refund_amount')} ELSE 0 END) AS earned,
 SUM(CASE WHEN c.correction_type='CASHBACK_EARN' THEN 1 ELSE 0 END) AS earn_instructions,
 MAX(CASE WHEN c.correction_type='CASHBACK_EARN' THEN {monetary('c.refund_amount')} END) AS eligible_earned
 FROM smartup_smartupcorrection c JOIN base b ON b.id=c.reconciliation_id GROUP BY c.reconciliation_id
), measured AS (
 SELECT b.*, sv.requested_total,
 CASE WHEN b.has_lines=1 AND COALESCE(sv.valid,1)=1 THEN COALESCE(t.sent_qty,0) END AS sent_qty,
 CASE WHEN b.has_lines=1 AND COALESCE(sv.valid,1)=1 AND (b.cancelled OR (b.archive_id IS NOT NULL AND b.has_products=1
      AND b.quantity_policy IN ('sold_quant','delivery_quant','return_quant') AND COALESCE(fv.valid,1)=1)) THEN 1 ELSE 0 END AS complete,
 COALESCE(t.final_qty,0) AS known_final,COALESCE(t.retained_qty,0) AS known_retained,
 COALESCE(t.removed_qty,0) AS known_removed,COALESCE(t.added_qty,0) AS known_added,
 COALESCE(t.increased_qty,0) AS known_increased,
 CASE WHEN b.spent IS NOT NULL OR m.refunded>0 THEN COALESCE(m.refunded,0) END AS refunded,
 CASE WHEN b.earned_version IS NOT NULL OR m.earned>0 THEN COALESCE(m.earned,0) END AS earned,
 CASE WHEN b.cancelled THEN 0 WHEN m.earn_instructions=1 THEN m.eligible_earned
      WHEN EXISTS(SELECT 1 FROM smartup_smartupreconciliationevent e WHERE e.reconciliation_id=b.id AND e.event='cashback_earn_zero') THEN 0 END AS eligible_earned
 FROM base b LEFT JOIN sent_valid sv ON sv.rid=b.id LEFT JOIN final_valid fv ON fv.rid=b.id
 LEFT JOIN totals t ON t.rid=b.id LEFT JOIN money m ON m.rid=b.id
), facts AS (
 SELECT m.*,CASE WHEN complete=1 THEN known_final END AS final_qty,
 CASE WHEN complete=1 THEN known_retained END AS retained_qty,
 CASE WHEN complete=1 THEN known_removed END AS removed_qty,
 CASE WHEN complete=1 THEN known_added END AS added_qty,
 CASE WHEN cancelled THEN 'cancelled' WHEN state='MANUAL_REVIEW' OR complete=0 THEN 'manual'
      WHEN known_removed>0 OR known_added>0 OR known_increased>0 OR discount_changed OR price_changed THEN 'changed'
      ELSE 'unchanged' END AS status
 FROM measured m
), filtered AS (SELECT * FROM facts WHERE 1=1 {self.extra_filters()})
"""
        return sql

    def extra_filters(self):
        clauses=[]
        if self.f.get('status'):
            clauses.append('status=%s');self.params.append(self.f['status'])
        if self.f.get('change')=='discount':clauses.append('discount_changed')
        elif self.f.get('change'):
            clauses.append('complete=1 AND EXISTS(SELECT 1 FROM lines l WHERE l.rid=facts.id AND l.change_type=%s)')
            self.params.append(self.f['change'])
        if self.f.get('sku'):
            clauses.append("EXISTS(SELECT 1 FROM lines l WHERE l.rid=facts.id AND LOWER(COALESCE(l.sku,'')) LIKE %s ESCAPE '\\')")
            self.params.append('%'+connection.ops.prep_for_like_query(self.f['sku'].lower())+'%')
        return ''.join(' AND '+c for c in clauses)

    def fetch(self, suffix, params=()):
        with connection.cursor() as cursor:
            cursor.execute(self.cte+suffix,[*self.params,*params])
            names=[c[0] for c in cursor.description]
            return [dict(zip(names,row)) for row in cursor.fetchall()]

    def summary(self):
        return self.fetch("""SELECT COUNT(*) AS total,
 SUM(CASE WHEN status<>'manual' AND complete=1 THEN 1 ELSE 0 END) AS checked,
 SUM(CASE WHEN status='unchanged' THEN 1 ELSE 0 END) AS unchanged,
 SUM(CASE WHEN status='changed' THEN 1 ELSE 0 END) AS changed,
 SUM(CASE WHEN status='cancelled' THEN 1 ELSE 0 END) AS cancelled,
 SUM(CASE WHEN status='manual' THEN 1 ELSE 0 END) AS manual,
 SUM(removed_qty) AS removed,SUM(added_qty) AS added,SUM(refunded) AS refunded,SUM(earned) AS earned,
 SUM(CASE WHEN complete=0 THEN 1 ELSE 0 END) AS missing
 FROM filtered""")[0]

    def orders(self, page=1, size=50):
        return self.fetch('SELECT id,at,order_number,deal_id,contract,customer_name,store_code,store_name,status,requested_total,sent_qty,final_qty,retained_qty,removed_qty,added_qty,refunded,earned,eligible_earned,complete FROM filtered ORDER BY at DESC,id DESC LIMIT %s OFFSET %s',[size,(page-1)*size])

    def products(self, added=False):
        metric='added' if added else 'removed'
        return self.fetch(f"""SELECT l.pid,l.sku,MIN(l.name) AS name,SUM(l.sent) AS sent,
 SUM(l.retained) AS retained,SUM(l.{metric}) AS quantity,
 SUM(CASE WHEN l.{metric}>0 THEN 1 ELSE 0 END) AS orders
 FROM lines l JOIN filtered f ON f.id=l.rid WHERE f.complete=1
 GROUP BY l.pid,l.sku HAVING SUM(l.{metric})>0 ORDER BY quantity DESC,l.pid LIMIT 20""")

    def stores(self):
        return self.fetch("""SELECT store_code,MIN(store_name) AS store_name,
 SUM(CASE WHEN status<>'manual' AND complete=1 THEN 1 ELSE 0 END) AS checked,
 SUM(CASE WHEN status='changed' THEN 1 ELSE 0 END) AS changed,
 SUM(CASE WHEN status='cancelled' THEN 1 ELSE 0 END) AS cancelled,
 SUM(removed_qty) AS removed,SUM(added_qty) AS added
 FROM filtered GROUP BY store_code ORDER BY checked DESC,store_code LIMIT 100""")
