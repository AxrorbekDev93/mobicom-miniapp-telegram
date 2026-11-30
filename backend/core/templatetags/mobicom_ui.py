"""Presentation of existing, permission-filtered admin links. No business queries."""
from collections import OrderedDict
from urllib.parse import urlsplit
from django import template
from django.contrib import admin
from django.urls import reverse

register = template.Library()
GROUPS = OrderedDict([
    ('trade', ('Savdo va mijozlar', 'shopping_bag', 'Buyurtmalar, savatchalar va mijozlar bilan ishlash')),
    ('catalog', ('Katalog va ombor', 'inventory_2', 'Mahsulotlar, kategoriyalar, rasmlar va qoldiqlar')),
    ('marketing', ('Mini app va xabarlar', 'campaign', 'Bannerlar, shaxsiy xabarlar, broadcast va promokodlar')),
    ('campaigns', ('Aksiya bo‘limi', 'local_offer', 'Aksiya kategoriyalari, highlightlar va rasmli kartalar')),
    ('finance', ('Qarzdorlik va cashback', 'account_balance_wallet', 'Qarzdorlik, limitlar va sadoqat dasturi')),
    ('imports', ('Import va integratsiya', 'sync_alt', 'Fayllar, Smartup tarixi va ma’lumot yuklash')),
    ('system', ('Tizim va sozlamalar', 'settings', 'Kirish huquqlari, xizmatlar va texnik yozuvlar')),
])
PRIORITY = {
    'trade':['/admin/orders/order/','/admin/customers/customer/','/admin/orders/order/kanban/','/admin/cart/cart/','/admin/orders/orderitem/','/admin/crm-workspace/','/admin/customers/offlinepurchase/','/admin/registrations/pendingregistration/'],
    'catalog':['/admin/products/product/','/admin/products/category/','/admin/stores/productstock/','/admin/products/productimageproxy/','/assortment/price-map/','/assortment/product-config-bulk/','/admin/products/producttopsortproxy/','/admin/stores/store/'],
    'marketing':['/admin/products/homepromotionsettings/','/admin/notifications/broadcastmessage/','/admin/notifications/directmessage/','/admin/products/homeherobanner/','/admin/products/productfeedbanner/','/admin/tracking/entrypromotion/','/admin/sales/promocode/'],
    'campaigns':['/admin/products/campaigncategory/','/admin/products/campaignvisualgroup/'],
    'finance':['/admin/debts/debtledgerentry/analytics/','/admin/debts/debtledgerentry/','/admin/debts/debtlimit/','/admin/loyalty/loyaltyaccount/','/admin/loyalty/cashbackpolicy/','/admin/loyalty/loyaltyledger/'],
    'imports':['/admin/imports/excelimportlog/','/admin/purchase-history/','/admin/crm/crmimportbatch/','/admin/debts/debtimportbatch/'],
    'system':['/admin/web-catalog/','/admin/auth/user/','/admin/auth/group/','/admin/stores/storeuseraccess/'],
}
LABELS = {
    'customers.customer': 'Mijozlar', 'customers.customerlog': 'Mijozlar o‘zgarishlari',
    'registrations.pendingregistration': 'Ro‘yxatdan o‘tish so‘rovlari',
    'products.product': 'Mahsulotlar', 'products.category': 'Kategoriyalar',
    'products.productimageproxy': 'Mahsulot rasmlari', 'products.homeherobanner': 'Bosh sahifa bannerlari',
    'products.campaigncategory': 'Aksiya kategoriyalari',
    'products.campaignvisualgroup': 'Highlightlar va rasmli kartalar',
    'products.homepromotionsettings': 'Bosh ekran aksiyalari',
    'products.homeshortcut': 'Bosh sahifa yorliqlari', 'products.categorysection': 'Kategoriya bo‘limlari',
    'products.homecategory': 'Bosh sahifa kategoriyalari',
    'orders.order': 'Buyurtmalar', 'orders.orderitem': 'Buyurtma mahsulotlari', 'orders.orderkanban': 'Kanban',
    'cart.cart': 'Savatchalar', 'cart.cartitem': 'Savatdagi mahsulotlar',
    'notifications.broadcastmessage': 'Broadcastlar', 'notifications.broadcastlog': 'Broadcast yetkazish tarixi',
    'notifications.directmessage': 'Shaxsiy xabarlar', 'notifications.salegroup': 'Savdo Telegram guruhlari',
    'imports.excelimportlog': 'Excel importlari',
    'stores.store': 'Do‘konlar va kontaktlar', 'stores.productstock': 'Ombor qoldiqlari',
    'stores.storeuseraccess': 'Do‘konlarga kirish huquqlari',
    'auth.user': 'Foydalanuvchilar', 'auth.group': 'Huquq guruhlari',
    'sales.personalsale': 'Shaxsiy chegirmalar', 'sales.globalsale': 'Umumiy chegirmalar',
    'sales.outletsale': 'Do‘kon chegirmalari', 'pricing.globaldiscount': 'Umumiy chegirma sozlamalari',
    'assortment.categoryassortmentsettings': 'Kategoriya assortiment sozlamalari',
    'assortment.productassortmentprofile': 'Mahsulot assortiment profillari',
    'assortment.salesmarginimport': 'Savdo va marja importlari',
    'assortment.configtemplate': 'Konfiguratsiya shablonlari', 'assortment.productconfig': 'Mahsulot konfiguratsiyalari',
    'tracking.miniappsession': 'Mini app sessiyalari', 'tracking.miniappevent': 'Mini app harakatlari',
    'debts.debtlimit': 'Qarzdorlik limitlari', 'debts.debtdispute': 'Qarzdorlik e’tirozlari',
    'debts.debtledgerentry': 'Qarzdorlik yozuvlari', 'debts.debtdailysession': 'Qarzdorlik sessiyalari',
    'debts.debtimportbatch': 'Qarzdorlik importlari', 'debts.debtauditlog': 'Qarzdorlik o‘zgarishlari',
    'lototron.coupontransaction': 'Kupon operatsiyalari', 'loyalty.loyaltyaccount': 'Cashback hisoblari',
    'crm.crmcustomerrow': 'CRM mijozlar jadvali', 'crm.crmissue': 'CRM muammolari',
    'crm.crmtask': 'CRM vazifalari', 'crm.crmcomment': 'CRM izohlari',
}

def _model_key(url):
    parts=urlsplit(url).path.strip('/').split('/')
    return '.'.join(parts[1:3]) if len(parts)>=3 and parts[0]=='admin' else ''

def _group(url):
    key=_model_key(url);path=urlsplit(url).path
    if key.startswith('products.campaign'):return 'campaigns'
    if 'import' in key or '/purchase-history' in path:return 'imports'
    if key.startswith(('debts.','loyalty.','lototron.')):return 'finance'
    if key.startswith(('auth.','tracking.miniapp','stores.storeuseraccess')):return 'system'
    if key=='notifications.salegroup':return 'system'
    if key.startswith(('notifications.','channel_posting.','sales.promo','tracking.entrypromotion')):return 'marketing'
    if key.startswith(('products.home','products.productfeedbanner','products.categorysection')):return 'marketing'
    if key.startswith(('customers.miniappordering','customers.orderingallowed','customers.telegramstart')):return 'marketing'
    if key.startswith(('products.','stores.','assortment.','new_arrivals.')) or path.startswith('/assortment/'):return 'catalog'
    if key.startswith(('customers.','registrations.','orders.','cart.','crm.','sales.','pricing.','smartup_analytics.')) or 'crm-workspace' in path:return 'trade'
    return 'system'

def _canonical(url):
    return '/admin/orders/order/kanban/' if urlsplit(url).path=='/admin/orders/orderkanban/' else url

def _walk(groups):
    for group in groups or []:
        for item in group.get('items',[]):
            if not item.get('has_permission'):continue
            if item.get('items'):
                for child in item['items']:
                    if child.get('has_permission'):yield child
            else:yield item

@register.simple_tag(takes_context=True)
def mobicom_catalog(context):
    request=context.get('request')
    if request is not None and hasattr(request,'_mobicom_ui_catalog'):return request._mobicom_ui_catalog
    rows=OrderedDict()
    def add(url,title,icon='',aliases=''):
        if not url:return
        url=str(url)
        if url.startswith('#'):return
        # Catalog links are internal, already approved by Django admin permissions.
        if not url.startswith('/') or url.startswith('//'):return
        url=_canonical(url);path=urlsplit(url).path
        if path.startswith('/admin/reports/'):return
        identity=path.rstrip('/')
        key=_model_key(url);original=str(title)
        if identity in rows:
            rows[identity]['search']+=' '+original+' '+aliases;return
        is_model_page=len(path.strip('/').split('/'))<=3 or path.endswith('/add/')
        label=LABELS.get(key,original) if is_model_page else original
        row={'url':url,'title':label,'icon':icon or GROUPS[_group(url)][1], 'group':_group(url), 'search':label+' '+original+' '+aliases}
        rows[identity]=row
    for item in _walk(context.get('sidebar_navigation',[])):
        add(item.get('link_callback') or item.get('link'),item.get('title',''),item.get('icon',''))
    for app in context.get('available_apps') or context.get('app_list') or []:
        for model in app.get('models',[]):
            add(model.get('admin_url') or model.get('add_url'),model.get('name',''),aliases=str(app.get('name','')))
    user=getattr(request,'user',None)
    if user is not None and user.is_active and user.is_staff:
        add(reverse('admin:index'),'Bosh sahifa','grid_view')
        if user.is_superuser or user.has_perm('orders.view_order'):
            add(reverse('mobi_dashboard'),'Dashboard','insights','statistika savdo ko‘rsatkich hisobot kpi')
        if user.is_superuser or user.has_perm('auth.add_user'):
            add('/admin/web-catalog/','Web katalog boshqaruvi','storefront','xodim login parol do‘kon viloyat narx qoldiq')
        if user.is_superuser:
            add(reverse('purchase_history_dashboard'),'Smartup xarid tarixi','sync_alt')
    home=reverse('admin:index')
    priorities=[home,reverse('mobi_dashboard'),reverse('admin:tracking_miniapp_analytics'),'/admin/notifications/broadcastmessage/','/admin/orders/order/kanban/']
    primary=[]
    for url in priorities:
        row=rows.pop(url.rstrip('/'),None)
        if row:
            if url==home:row.update(title='Bosh sahifa',icon='grid_view')
            elif 'miniappsession/analytics' in url:row.update(title='Mini App Analitika',icon='monitoring')
            primary.append(row)
    path=getattr(request,'path','')
    active_paths=[urlsplit(row['url']).path for row in [*primary,*rows.values()] if (path==home if row['url']==home else path.startswith(urlsplit(row['url']).path))]
    active_path=max(active_paths,key=len) if active_paths else None
    for row in [*primary,*rows.values()]:
        p=urlsplit(row['url']).path
        row['active']=p==active_path
    groups=[]
    for key,(title,icon,description) in GROUPS.items():
        items=[row for row in rows.values() if row['group']==key]
        order={url:i for i,url in enumerate(PRIORITY.get(key,[]))}
        items.sort(key=lambda row:order.get(urlsplit(row['url']).path,1000))
        if items:
            groups.append({'key':key,'title':title,'icon':icon,'description':description,'items':items,'active':any(x['active'] for x in items)})
    pages=[*primary,*[row for group in groups for row in group['items']]]
    for page in pages:page['group_title']=GROUPS[page['group']][0]
    result={'primary':primary,'groups':groups,'pages':pages,'count':len(pages),'home':home}
    if request is not None:request._mobicom_ui_catalog=result
    return result

@register.simple_tag
def mobicom_page(request,opts=None):
    path=getattr(request,'path','')
    model=getattr(opts,'label_lower','')
    return {'protected':model=='notifications.broadcastmessage' or path.startswith(('/admin/notifications/broadcastmessage/','/assortment/price-map/','/assortment/similar-products/','/admin/tracking/miniappsession/analytics')),
            'home':path==reverse('admin:index'), 'title':LABELS.get(model),'model':model,
            'form_title':'Yangi yozuv' if opts and path.endswith('/add/') else 'Ma’lumotlarni tahrirlash' if opts and path.endswith('/change/') else ''}

@register.simple_tag(takes_context=True)
def mobicom_context(context):
    request=context.get('request');user=getattr(request,'user',None)
    if user is not None and user.is_active and user.is_staff and 'sidebar_navigation' not in context:
        for key,value in admin.site.each_context(request).items():
            if key not in context:context[key]=value
    return ''

@register.filter
def mobicom_label(value):
    model=getattr(value,'label_lower','')
    return LABELS.get(model,str(getattr(value,'verbose_name_plural',value)))


CHOICE_LABELS = {'All': 'Barchasi', 'Any date': 'Istalgan sana', 'Today': 'Bugun', 'Past 7 days': 'So‘nggi 7 kun',
                 'This month': 'Shu oy', 'This year': 'Shu yil', 'No date': 'Sanasiz', 'Has date': 'Sanali',
                 'Yes': 'Ha', 'No': 'Yo‘q', 'Unknown': 'Noma’lum', 'Empty': 'Bo‘sh', 'Not empty': 'Bo‘sh emas'}


@register.filter
def mobicom_choice(value):
    """Uzbek label for Django's built-in (English) admin filter choices; other labels pass through."""
    text = str(value)
    for english, uzbek in CHOICE_LABELS.items():
        if text == english:
            return uzbek
        if text.startswith(english + ' ('):  # with facet counts, e.g. "All (12)"
            return uzbek + text[len(english):]
    return value
