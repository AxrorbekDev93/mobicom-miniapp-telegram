"""Read-only order-created cohort; leaf EXISTS prevents retry/event multiplication."""
from .query import EvidenceQuery
from .source import parse_json

METRICS = [('total','Jami buyurtmalar'),('sent','Smartupga uzatilgan'),('archived','Arxivda tasdiqlangan'),('processing','Jarayonda'),('errors','Xatolar / e’tibor kerak'),('changed','O‘zgartirilgan')]

class DailyQuery:
    def __init__(self, filters):
        self.query = EvidenceQuery(dict(start=filters['start'],end=filters['end'],cohort=True))
        self.sql = self.query.cte + """, leaves AS (
 SELECT s.*,COALESCE(s.order_id,p.order_id) AS source_order_id,
 CASE WHEN s.synced_at IS NOT NULL AND s.smartup_order_id<>'' AND EXISTS(
  SELECT 1 FROM smartup_smartupreconciliation r WHERE r.sync_id=s.id AND r.deal_id=s.smartup_order_id
 ) THEN 1 ELSE 0 END AS sent_ok,
 CASE WHEN EXISTS(SELECT 1 FROM smartup_smartuparchivesnapshot a
  JOIN smartup_smartupreconciliation r ON r.sync_id=a.sync_id AND r.deal_id=a.smartup_order_id
  WHERE a.sync_id=s.id AND a.smartup_order_id=s.smartup_order_id
  AND EXISTS(SELECT 1 FROM smartup_smartupreconciliationevent e WHERE e.reconciliation_id=r.id AND e.event='archived')) THEN 1 ELSE 0 END AS archive_ok,
 CASE WHEN s.status IN ('failed','blocked','manual_review','unknown_write_result') OR EXISTS(
  SELECT 1 FROM smartup_smartupreconciliation r WHERE r.sync_id=s.id AND (r.state='MANUAL_REVIEW' OR r.last_error<>'' OR EXISTS(
   SELECT 1 FROM smartup_smartupcorrection c WHERE c.reconciliation_id=r.id AND c.status='FAILED')))
  THEN 1 ELSE 0 END AS error_flag,
 CASE WHEN EXISTS(SELECT 1 FROM facts f WHERE f.sync_id=s.id AND f.complete=1 AND f.status='changed') THEN 1 ELSE 0 END AS changed_flag,
 CASE WHEN EXISTS(SELECT 1 FROM smartup_smartupreconciliation r WHERE r.sync_id=s.id AND EXISTS(
 SELECT 1 FROM smartup_smartupreconciliationevent e WHERE e.reconciliation_id=r.id AND e.event IN ('cancelled','order_cancelled'))) THEN 1 ELSE 0 END AS cancelled_flag
 FROM smartup_smartupordersync s LEFT JOIN smartup_smartupordersync p ON p.id=s.parent_id
 WHERE NOT EXISTS(SELECT 1 FROM smartup_smartupordersync child WHERE child.parent_id=s.id)
), grouped AS (
 SELECT source_order_id,COUNT(*) AS deliveries,MIN(sent_ok) AS sent,MIN(archive_ok) AS archived,
 MAX(error_flag) AS errors,MAX(changed_flag) AS changed,MIN(cancelled_flag) AS cancelled,
 SUM(sent_ok) AS sent_deliveries,SUM(archive_ok) AS archive_deliveries,
 MAX(CASE WHEN status IN ('pending','processing','waiting_smartup','retry','waiting_comparison','comparing','compare_retry','archive_not_found','dry_run_ready') OR
 (sent_ok=1 AND archive_ok=0 AND cancelled_flag=0) OR EXISTS(SELECT 1 FROM smartup_smartupreconciliation r WHERE r.sync_id=leaves.id AND r.state='CORRECTION_PENDING') THEN 1 ELSE 0 END) AS processing
 FROM leaves GROUP BY source_order_id
), daily AS (
 SELECT o.id,o.order_number,o.created_at,o.status AS order_status,c.full_name AS customer_name,
 COALESCE(g.deliveries,0) AS deliveries,COALESCE(g.sent,0) AS sent,COALESCE(g.archived,0) AS archived,
 COALESCE(g.processing,0) AS processing,COALESCE(g.errors,0) AS errors,COALESCE(g.changed,0) AS changed,
 COALESCE(g.cancelled,0) AS cancelled,COALESCE(g.sent_deliveries,0) AS sent_deliveries,
 COALESCE(g.archive_deliveries,0) AS archive_deliveries,
 CASE WHEN g.source_order_id IS NULL THEN 1 ELSE 0 END AS untracked
 FROM orders o JOIN customers c ON c.id=o.customer_id LEFT JOIN grouped g ON g.source_order_id=o.id
 WHERE o.created_at>=%s AND o.created_at<%s
) """
        self.params = [*self.query.params,*self.query.params[:2]]

    def fetch(self, suffix, params=()):
        from django.db import connection
        with connection.cursor() as c:
            c.execute(self.sql+suffix,[*self.params,*params])
            return [dict(zip([d[0] for d in c.description],r)) for r in c.fetchall()]

    def summary(self):
        return self.fetch('SELECT COUNT(*) AS total,'+','.join('COALESCE(SUM('+k+'),0) AS '+k for k in ('sent','archived','processing','errors','changed','cancelled','untracked'))+' FROM daily')[0]

    def orders(self, metric='total', page=1):
        allowed={k for k,_ in METRICS}|{'untracked','cancelled'}
        if metric not in allowed:metric='total'
        where='1=1' if metric=='total' else metric+'=1'
        count=self.fetch('SELECT count(*) AS n FROM daily WHERE '+where)[0]['n']
        pages=max(1,(count+49)//50);page=min(page,pages)
        rows=self.fetch('SELECT * FROM daily WHERE '+where+' ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s',[50,(page-1)*50])
        return rows,count,page,pages


def deliveries(order_id):
    from django.db import connection
    sql="""SELECT s.id,s.status,s.store_code,s.smartup_order_id,s.synced_at,s.last_error_code,
 ss.id AS intent_id,ss.payload_hash,ss.created_at AS intent_at,r.id AS reconciliation_id,r.state,r.last_error,
 (SELECT count(*) FROM smartup_smartupsyncattempt t WHERE t.sync_id=s.id) AS attempts,
 (SELECT count(*) FROM smartup_smartuparchivesnapshot a WHERE a.sync_id=s.id AND a.smartup_order_id=s.smartup_order_id) AS archive_snapshots
 FROM smartup_smartupordersync s LEFT JOIN smartup_smartupordersync p ON p.id=s.parent_id
 LEFT JOIN smartup_smartupsentsnapshot ss ON ss.sync_id=s.id
 LEFT JOIN smartup_smartupreconciliation r ON r.sync_id=s.id
 WHERE COALESCE(s.order_id,p.order_id)=%s AND NOT EXISTS(SELECT 1 FROM smartup_smartupordersync ch WHERE ch.parent_id=s.id)
 ORDER BY s.store_code,s.id"""
    with connection.cursor() as c:
        c.execute(sql,[order_id]);return [dict(zip([d[0] for d in c.description],r)) for r in c.fetchall()]
