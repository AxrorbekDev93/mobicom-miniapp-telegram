"""Web-side quarantine inbox. Buttons request verification; never change a customer."""
import json,uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction,connection
from django.utils import timezone
from .models import BranchReview,BranchReviewEvent
CHAT='-5208012449'
TERMINAL=('RESOLVED','CANCELLED')

def held(order_id):
    return BranchReview.objects.filter(order_id=order_id).exclude(status__in=TERMINAL).exists()

def telegram(method,body):
    import requests
    # Worker monitoring credentials belong to a different bot. Review callbacks
    # and customer consent must use the existing Mini App / sale-group bot.
    token=getattr(settings,'SALE_GROUP_TELEGRAM_BOT_TOKEN',settings.TELEGRAM_BOT_TOKEN) or ''
    if not token:return {'ok':False,'error_code':401}
    try:
        result=requests.post('https://api.telegram.org/bot'+token+'/'+method,json=body,timeout=15).json()
        return result if isinstance(result,dict) else {'ok':False}
    except Exception:return {'ok':False}

def text(review):
    e=review.evidence
    actual=', '.join(str(r.get('name') or r.get('store_code')) for r in e.get('smartup_rooms',[])) or 'Aniq biriktirilgan do‘kon topilmadi'
    lines=['⚠️ Mijoz / do‘kon mosligi tekshiruvi',
     'Buyurtma: '+str(e.get('order_number','')),'Mijoz: '+str(e.get('customer_name','')),
     'Smartup mijoz ID: '+str(e.get('person_id','')),
     'Mini App: '+str(e.get('mini_store_name') or e.get('mini_store','')),
     'Smartup: '+actual,
     'Buyurtma manbasi: '+', '.join(map(str,e.get('order_stores',[]))),
     '', 'Xato tomondagi mijoz ma’lumotini o‘zingiz tuzating, keyin tegishli tugmani bosing. Ikkinchi tomondagi mijoz o‘zgartirilmaydi.']
    if e.get('mini_app_removed'):lines+=['','🗑 Buyurtma Mini App ro‘yxatidan olib tashlangan. Smartupga qayta yuborilmaydi.']
    elif review.status=='RESOLVED':lines+=['','✅ Smartupga yuborildi. ID: '+str(e.get('deal_id',''))]
    elif review.status=='CANCELLED':lines+=['','Buyurtma bekor qilingan; yuborilmaydi.']
    elif review.status in ('VERIFY_PENDING','VERIFYING','PRICE_ACCEPT_PENDING'):lines+=['','⏳ Qayta tekshirilmoqda.']
    elif review.status=='WAIT_CUSTOMER':lines+=['','⏳ Mijozning yangi summa bo‘yicha tasdig‘i kutilmoqda. Filialga yuborilmaydi.']
    elif review.status=='PRICE_REJECTED':lines+=['','❌ Mijoz yangi summani tasdiqlamadi. Buyurtma yuborilmaydi.']
    elif review.status=='PRICE_EXPIRED':lines+=['','Mijozga yuborilgan narx taklifi muddati tugagan. Qayta tekshiruv kerak.']
    else:lines+=['','⏸ Buyurtma filial guruhlariga yuborilmay turibdi.']
    reasons={'customer_room_missing':'Mijoz kerakli Smartup filialiga hali biriktirilmagan',
      'store_customer_mismatch':'Mijoz va buyurtma filiali hali mos emas','price_mismatch':'Narxlar mos emas',
      'insufficient_stock':'Yangi filialda qoldiq yetarli emas','branch_cashback_policy_changed':'Yangi filialda cashback sharti boshqacha; alohida tekshiruv kerak',
      'branch_order_requires_manual_review':'Oldingi yuborish yoki buyurtma holatini qo‘lda tekshirish kerak',
      'branch_customer_changed_during_check':'Tekshiruv vaqtida mijoz ma’lumoti o‘zgargan','price_customer_delivery_failed':'Mijozga xabar yetkazilmadi. Mijoz botni ishga tushirganini tekshiring','price_no_available_items':'Yangi filialda buyurtmadagi mahsulotlarning hech biri yetarli emas. Davom ettirish uchun mahsulot mavjud bo‘lishi kerak','price_confirmation_requires_manual_review':'Narx, promo yoki cashbackni qayta hisoblash qo‘lda tekshiruv talab qiladi','branch_verification_failed':'Qayta tekshirish yakunlanmadi; qayta urinib ko‘ring'}
    if review.error:lines+=['Sabab: '+reasons.get(review.error,review.error)]
    return '\n'.join(lines)[:3800]

def keyboard(review):
    if review.status in TERMINAL or review.status in ('VERIFY_PENDING','VERIFYING','WAIT_CUSTOMER','PRICE_ACCEPT_PENDING'):return {'inline_keyboard':[]}
    return {'inline_keyboard':[[{'text':'✅ Smartupdan tuzatdim','callback_data':'brfix|'+review.token.hex+'|smartup'}],
      [{'text':'✅ Mini Appdan tuzatdim','callback_data':'brfix|'+review.token.hex+'|mini'}]]}

def publish(review):
    review=BranchReview.objects.get(pk=review.pk)
    # Mark an uncertain initial send so a timeout can never create duplicate alerts.
    if not review.message_id:
        with transaction.atomic():
            r=BranchReview.objects.select_for_update().get(pk=review.pk)
            if r.message_id:review=r
            elif r.delivery_state=='SENDING':return False
            else:r.delivery_state='SENDING';r.save(update_fields=['delivery_state','updated_at']);review=r
        if not review.message_id:
            result=telegram('sendMessage',{'chat_id':review.chat_id,'text':text(review),'reply_markup':keyboard(review)})
            if not result.get('ok'):
                if result.get('error_code'):BranchReview.objects.filter(pk=review.pk).update(delivery_state='PENDING')
                return False
            BranchReview.objects.filter(pk=review.pk).update(message_id=result['result']['message_id'],delivery_state='SENT')
            return True
    BranchReview.objects.filter(pk=review.pk).update(delivery_state='EDIT_PENDING')
    result=telegram('editMessageText',{'chat_id':review.chat_id,'message_id':review.message_id,'text':text(review),'reply_markup':keyboard(review)})
    ok=bool(result.get('ok') or 'message is not modified' in result.get('description','').lower())
    if ok:BranchReview.objects.filter(pk=review.pk).update(delivery_state='SENT')
    return ok

def callback(data):
    cb=data.get('callback_query') or {};raw=cb.get('data','')
    if not raw.startswith('brfix|'):return False
    from notifications.services import _answer_callback_query
    def answer(msg):_answer_callback_query(cb.get('id',''),msg);return True
    try:
        _,token,side=raw.split('|');token=uuid.UUID(hex=token)
        if side not in ('mini','smartup'):return answer('Noma’lum amal')
        row=BranchReview.objects.filter(token=token).first();msg=cb.get('message') or {};actor=(cb.get('from') or {}).get('id')
        if not row or str((msg.get('chat') or {}).get('id'))!=CHAT or row.chat_id!=CHAT or msg.get('message_id')!=row.message_id or not isinstance(actor,int):return answer('Bu xabar faol tekshiruvga tegishli emas')
        member=telegram('getChatMember',{'chat_id':CHAT,'user_id':actor})
        if not member.get('ok') or member.get('result',{}).get('status') not in ('creator','administrator','member'):return answer('Guruh a’zoligi tasdiqlanmadi')
        with transaction.atomic():
            row=BranchReview.objects.select_for_update().get(pk=row.pk)
            if row.status in TERMINAL:return answer('Bu tekshiruv yakunlangan')
            if row.status in ('VERIFY_PENDING','VERIFYING','WAIT_CUSTOMER','PRICE_ACCEPT_PENDING'):return answer('Tekshiruv allaqachon navbatda')
            with connection.cursor() as c:
                c.execute('SELECT status,write_started_at,smartup_order_id FROM smartup_smartupordersync WHERE id=%s'+(' FOR UPDATE' if connection.vendor=='postgresql' else ''),[row.sync_id]);sync=c.fetchone()
            if not sync or sync[1] or sync[2] or sync[0] in ('processing','synced','unknown_write_result'):return answer('Yuborish jarayoni boshlangan; takroriy so‘rov qabul qilinmadi')
            row.status='VERIFY_PENDING';row.side=side;row.actor_id=actor;row.request_count+=1;row.error='';row.lease_until=None
            row.save(update_fields=['status','side','actor_id','request_count','error','lease_until','updated_at'])
            BranchReviewEvent.objects.create(review=row,event='operator_corrected_'+side,actor_id=actor,data={'request':row.request_count})
        publish(row)
        return answer('Qayta tekshiruvga olindi. Mijoz ma’lumotlari avtomatik o‘zgartirilmaydi.')
    except Exception:return answer('Tekshiruv so‘rovi qabul qilinmadi; qayta urinib ko‘ring')
