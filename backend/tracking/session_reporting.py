"""Observed V3 sessions; missing history is distinct from a measured zero."""
from collections import Counter
from dataclasses import replace
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from .models import AnalyticsCoverage
from .p1_reporting import Dataset, change

TASHKENT = ZoneInfo('Asia/Tashkent')
WEEKDAYS = ('Dushanba','Seshanba','Chorshanba','Payshanba','Juma','Shanba','Yakshanba')


def observed_dataset(filters, now, access_codes=None):
    coverage = dict(AnalyticsCoverage.objects.values_list('metric','available_from'))
    beginning = coverage.get('p1_events')
    # Only clamp when an actually observed interval exists. Entirely uncovered
    # periods retain null metrics, never a fictional empty/zero interval.
    start = max(filters.start, beginning) if beginning else filters.start
    scoped = replace(filters, start=start) if start < min(filters.end, now) else filters
    data = Dataset(scoped, now, access_codes=access_codes)
    trusted_ids = {e['miniapp_session_id'] for e in data.all_events} | {o['session_id'] for o in data.raw_orders}
    data.cohort = [s for s in data.cohort if s['id'] in trusted_ids]
    data.requested_filters = filters
    data.observed_from = start if beginning and start < data.end else None
    data.partial = bool(data.observed_from and data.observed_from > filters.start)
    return data


def session_summary(data):
    if not data.available('p1_events'):
        return dict.fromkeys(('sessions','unique_visitors','average_session_seconds','sessions_per_user','returning_visitors'))
    sessions = {s['id']:s for s in data.cohort}
    counts = Counter(s['customer_id'] for s in sessions.values() if s['customer_id'] is not None)
    total = len(sessions)
    durations = [max(0,min(86400,(min(s['last_seen_at'],data.end)-s['started_at']).total_seconds())) for s in sessions.values()]
    return {'sessions':total,'unique_visitors':len(counts),
            'average_session_seconds':round(sum(durations)/total,2) if total else None,
            'sessions_per_user':round(total/len(counts),2) if counts else None,
            'returning_visitors':sum(n>1 or bool(data.first.get(cid) and data.first[cid]<data.f.start) for cid,n in counts.items())}


def activity(data, previous, requested, now):
    start = getattr(data,'observed_from',None)
    end = min(requested.end,now)
    ready = start is not None and data.available('p1_events')
    def known(a,b,ds):
        boundary = ds.coverage.get('p1_events')
        return bool(boundary and max(a,boundary) < min(b,ds.end))
    def sessions(ds):
        return {s['id']:s for s in ds.cohort}.values()
    current = list(sessions(data)); old = list(sessions(previous))
    day = requested.start.astimezone(TASHKENT).date()
    last = (end-timedelta(microseconds=1)).astimezone(TASHKENT).date()
    daily=[]; offset=requested.end-requested.start
    while day<=last:
        a=datetime.combine(day,time.min,TASHKENT);b=min(a+timedelta(days=1),end)
        pa=a-offset;pb=pa+(b-a)
        n=sum(a<=s['started_at']<b for s in current) if known(a,b,data) else None
        # Compare only equally complete buckets, never a partial current day to a full day.
        complete=bool(data.coverage.get('p1_events') and a>=data.coverage['p1_events'])
        old_complete=bool(previous.coverage.get('p1_events') and pa>=previous.coverage['p1_events'] and pb<=previous.end)
        p=sum(pa<=s['started_at']<pb for s in old) if complete and old_complete else None
        daily.append({'label':day.isoformat(),'sessions':n,'previous_sessions':p,'previous_label':pa.date().isoformat(),
                      'partial':n is not None and not complete,'change':change(n,p)})
        day+=timedelta(days=1)
    hourly=[{'label':f'{h:02}:00','hour':h,'sessions':None,'previous_sessions':None} for h in range(24)]
    cells={(d,h):{'weekday':d,'hour':h,'sessions':None} for d in range(7) for h in range(24)}
    # Initialize observed clock slots only. Future hours and uncovered days stay null.
    if ready:
        cursor=start.astimezone(TASHKENT).replace(minute=0,second=0,microsecond=0)
        while cursor<end:
            hourly[cursor.hour]['sessions']=0;cells[(cursor.weekday(),cursor.hour)]['sessions']=0
            cursor+=timedelta(hours=1)
        for s in current:
            at=s['started_at'].astimezone(TASHKENT)
            hourly[at.hour]['sessions']=(hourly[at.hour]['sessions'] or 0)+1
            cells[(at.weekday(),at.hour)]['sessions']=(cells[(at.weekday(),at.hour)]['sessions'] or 0)+1
    top=sorted([r for r in hourly if r['sessions']],key=lambda r:(-r['sessions'],r['hour']))[:3]
    busiest=max([r for r in daily if r['sessions'] is not None],key=lambda r:r['sessions'],default=None)
    maximum=max([r['sessions'] or 0 for r in cells.values()]+[1])
    heatmap=[{'label':WEEKDAYS[d],'cells':[{**cells[(d,h)],'intensity':round((cells[(d,h)]['sessions'] or 0)/maximum,3)} for h in range(24)]} for d in range(7)]
    return {'timezone':'Asia/Tashkent','observed_from':start,'until':end,'partial':getattr(data,'partial',False),
            'summary':session_summary(data),'daily':daily,'hourly':hourly,'top_hours':top,'busiest_day':busiest,'heatmap':heatmap}
