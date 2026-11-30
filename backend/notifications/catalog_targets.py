"""Admin-only combined selector. Does not expose collections in public categories."""
import re
from django import forms
from django.http import JsonResponse
from django.db.models import Value,F,CharField,Q
from django.db.models.functions import Concat,Cast
from products.models import Category
from products.feed_api import eligible

def collections():
    return eligible().filter(destination_type='collection',collection_items__isnull=False).distinct()

def selected_target(value):
    if not isinstance(value,str) or not re.fullmatch(r'(category|collection):[1-9][0-9]{0,15}',value):
        raise forms.ValidationError('Kategoriya yoki maxsus to‘plamni tanlang.')
    kind,pk=value.split(':')
    target=(Category.objects.filter(is_active=True) if kind=='category' else collections()).filter(pk=pk).first()
    if target is None:raise forms.ValidationError('Tanlangan kategoriya/to‘plam hozir faol emas yoki mavjud emas.')
    return kind,target

def catalog_targets_response(request):
    if request.method!='GET':return JsonResponse({'error':'METHOD_NOT_ALLOWED'},status=405)
    try:
        page=int(request.GET.get('page','1'))
        if not 1<=page<=100000:raise ValueError
    except ValueError:return JsonResponse({'error':'INVALID_PAGE'},status=400)
    term=request.GET.get('term','')[:200]
    categories=Category.objects.filter(is_active=True,name__icontains=term)
    groups=collections().filter(Q(collection_name__icontains=term)|Q(name__icontains=term))
    if not (request.user.has_perm('products.view_category') or request.user.has_perm('products.change_category')):categories=categories.none()
    if not (request.user.has_perm('products.view_productfeedbanner') or request.user.has_perm('products.change_productfeedbanner')):groups=groups.none()
    categories=categories.order_by().annotate(key=Concat(Value('category:'),Cast('pk',CharField())),label=F('name')).values('key','label')
    groups=groups.order_by().annotate(key=Concat(Value('collection:'),Cast('pk',CharField())),label=Concat('collection_name',Value(' — Maxsus to‘plam'))).values('key','label')
    rows=list(categories.union(groups,all=True).order_by('label','key')[(page-1)*20:page*20+1])
    response=JsonResponse({'results':[{'id':r['key'],'text':r['label']} for r in rows[:20]],'pagination':{'more':len(rows)>20}})
    response['Cache-Control']='private, no-store'
    return response
