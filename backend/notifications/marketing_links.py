"""Recipient-bound Mini App launch links. No send, redirect, or DB mutation."""
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from django.conf import settings
from django.core import signing
from django.utils import timezone
from rest_framework.exceptions import ValidationError

SALT='mobicom.marketing.launch.v1'
MAX_AGE=7*24*60*60


def campaign_url(kind, message, customer):
    url=getattr(settings,'WEBAPP_URL','') or ''
    if not url:return url
    token=signing.dumps({'k':kind,'m':message.pk,'c':customer.pk},salt=SALT,compress=True)
    parts=urlsplit(url)
    params=[(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k!='mc']
    fragment = parts.fragment
    if kind in ('broadcast','direct') and getattr(message,'webapp_destination','home') != 'home':
        from registrations.deep_links import normalize_target, target_route
        target = ''
        if message.webapp_destination == 'product' and message.webapp_product_id and message.webapp_product.is_active:
            target = normalize_target('product_' + message.webapp_product.sap_id)
        elif message.webapp_destination == 'category' and message.webapp_category_id and message.webapp_category.is_active:
            target = normalize_target('category_' + str(message.webapp_category_id))
        elif message.webapp_destination == 'collection' and message.webapp_collection_id:
            from products.feed_api import eligible
            if eligible().filter(pk=message.webapp_collection_id,destination_type='collection').exists():
                target = normalize_target('collection_' + str(message.webapp_collection_id))
        params = [(k,v) for k,v in params if k not in ('startapp','tgWebAppStartParam')]
        if target: params.append(('startapp',target))
        fragment = target_route(target) or '/'
    params.append(('mc',token))
    return urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(params),fragment))


def resolve_campaign(token, customer, now=None):
    from .models import BroadcastMessage,BroadcastLog,DirectMessage
    now=now or timezone.now()
    try:
        data=signing.loads(token,salt=SALT,max_age=MAX_AGE)
        if not isinstance(data,dict) or set(data)!={'k','m','c'} or data['c']!=customer.pk:raise ValueError
        kind=data['k'];pk=data['m']
        if type(pk) is not int or pk<1:raise ValueError
        if kind=='broadcast':
            message=BroadcastMessage.objects.filter(pk=pk,include_webapp_button=True).first()
            sent=BroadcastLog.objects.filter(broadcast_id=pk,telegram_id=customer.telegram_id,status='sent').order_by('sent_at').values_list('sent_at',flat=True).first()
        elif kind=='direct':
            message=DirectMessage.objects.filter(pk=pk,customer=customer,status='sent',include_webapp_button=True).first()
            sent=message.sent_at if message else None
        else:raise ValueError
        if not message or not sent or sent>now:raise ValueError
    except (signing.BadSignature,ValueError,TypeError,KeyError):
        raise ValidationError('INVALID_CAMPAIGN') from None
    return {'source':'marketing_v1','campaign_key':f'{kind}:{pk}','campaign_kind':kind,'message_id':pk,'sent_at':sent.isoformat()}
