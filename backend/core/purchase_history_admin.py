import json
import subprocess
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from datetime import datetime
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.views.decorators.http import require_http_methods


class ImportForm(forms.Form):
    start=forms.DateField(label='Boshlanish sanasi',widget=forms.DateInput(attrs={'type':'date'}))
    end=forms.DateField(label='Tugash sanasi',widget=forms.DateInput(attrs={'type':'date'}))

    def clean(self):
        cleaned=super().clean();a=cleaned.get('start');b=cleaned.get('end')
        if a and b and (a>b or b>=datetime.now(ZoneInfo('Asia/Tashkent')).date() or (b-a).days>365):
            raise forms.ValidationError('Faqat tugagan kunlar. Sana oralig‘i 1–366 kun bo‘lsin.')
        return cleaned


def control(action,payload=None):
    result=subprocess.run(['/var/www/mobicom/.venv/bin/python','/opt/mobicom-purchase-history/server-control.py',action],
                          input=json.dumps(payload or {}),text=True,capture_output=True,timeout=20)
    if result.returncode:raise RuntimeError('Xarid tarixi bazasiga ulanishda xato. Server logini tekshiring.')
    return json.loads(result.stdout)


@require_http_methods(['GET','POST'])
def dashboard(request):
    if not request.user.is_superuser:raise PermissionDenied
    form=ImportForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:
            values=form.cleaned_data
            result=control('enqueue',{'start':values['start'].isoformat(),'end':values['end'].isoformat(),'requested_by':request.user.get_username()})
            messages.success(request,'Yuklash navbatga qo‘yildi. Smartup connectori ishga tushganda natija shu yerda ko‘rinadi.')
            return redirect('purchase_history_dashboard')
        except RuntimeError as exc:form.add_error(None,str(exc))
    data={};error=''
    try:data=control('status')
    except RuntimeError as exc:error=str(exc)
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    seen=data.get('settings',{}).get('worker_seen_at')
    stamp=parse_datetime(seen) if seen else None
    online=bool(stamp and timezone.now()-stamp<timedelta(minutes=10))
    for key in ('next_due','worker_seen_at'):
        raw=data.get('settings',{}).get(key)
        data.get('settings',{})[key+'_display']=parse_datetime(raw).strftime('%d.%m.%Y %H:%M') if raw else '—'
    for job in data.get('jobs',[]):
        for key in ('created_at','finished_at'):
            raw=job.get(key)
            job[key+'_display']=parse_datetime(raw).strftime('%d.%m.%Y %H:%M') if raw else '—'
    context={**admin.site.each_context(request),'title':'Smartup xarid tarixi',
             'form':form,'data':data,'service_error':error,'worker_online':online,
             'default_start':(datetime.now(ZoneInfo('Asia/Tashkent')).date()-timedelta(days=10)).isoformat(),
             'default_end':(datetime.now(ZoneInfo('Asia/Tashkent')).date()-timedelta(days=1)).isoformat()}
    return TemplateResponse(request,'admin/purchase_history/dashboard.html',context)


urlpatterns=[path('',admin.site.admin_view(dashboard),name='purchase_history_dashboard')]
