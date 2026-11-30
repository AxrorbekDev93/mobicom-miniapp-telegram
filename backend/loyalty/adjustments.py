"""Manual postings share the automatic ledger's customer -> account lock order."""
import hashlib
import io
import json
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from .models import AdjustmentEvidence, LoyaltyAccount, LoyaltyLedger, ManualAdjustment
from .services import post_entry

MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 10 * 1024 * 1024
MAX_FILES = 5
MAX_AMOUNT = Decimal('999999999999.99')


def require_permission(operator, *, reversal=False):
    permission = 'reverse_adjustment' if reversal else 'adjust_balance'
    if not (operator.is_active and operator.is_staff
            and operator.has_perm('loyalty.' + permission)
            and operator.has_perm('loyalty.view_loyaltyaccount')):
        raise PermissionDenied


def prepare_evidence(uploads):
    uploads = list(uploads)
    if len(uploads) > MAX_FILES:
        raise ValidationError('Ko‘pi bilan 5 ta dalil fayli yuklang.')
    result = []
    total = 0
    for upload in uploads:
        raw = upload.read(MAX_FILE + 1)
        total += len(raw)
        if not raw or len(raw) > MAX_FILE or total > MAX_TOTAL:
            raise ValidationError('Har bir fayl 5 MB, jami 10 MB gacha bo‘lsin; bo‘sh fayl qabul qilinmaydi.')
        filename = PurePosixPath(upload.name.replace('\\', '/')).name
        if len(filename) > 200 or any(ord(c) < 32 for c in filename):
            raise ValidationError('Fayl nomi yaroqsiz yoki juda uzun.')
        suffix = PurePosixPath(filename).suffix.lower()
        if suffix == '.pdf' and raw.startswith(b'%PDF-') and b'%%EOF' in raw[-1024:]:
            content_type = 'application/pdf'
        elif suffix in ('.jpg', '.jpeg', '.png'):
            try:
                with Image.open(io.BytesIO(raw)) as image:
                    expected = 'PNG' if suffix == '.png' else 'JPEG'
                    if image.format != expected:
                        raise ValueError
                    image.verify()
                content_type = 'image/png' if expected == 'PNG' else 'image/jpeg'
            except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
                raise ValidationError('Rasm fayli yaroqsiz.') from exc
        else:
            raise ValidationError('Faqat PDF, PNG yoki JPEG dalil fayllari qabul qilinadi.')
        result.append(dict(filename=filename, content_type=content_type, content=raw,
                           size=len(raw), sha256=hashlib.sha256(raw).hexdigest()))
    return result


def exact_amount(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount == 0 or abs(amount) > MAX_AMOUNT or amount != amount.quantize(Decimal('.01')):
            raise ValueError
        return amount.quantize(Decimal('.01'))
    except (ValueError, InvalidOperation) as exc:
        raise ValidationError('Summa noldan farqli va ko‘pi bilan ikki kasr xonali bo‘lsin.') from exc


def adjust_balance(*, account_id, operator, key, amount=None, reason=None, note,
                   order_id=None, uploads=(), reversal_id=None):
    """Validate before locking, then commit ledger, balance, metadata and bytes together."""
    require_permission(operator, reversal=reversal_id is not None)
    try:
        key = uuid.UUID(str(key))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError('Operatsiya kaliti yaroqsiz.') from exc
    note = (note or '').strip()
    if not note or len(note) > 4000:
        raise ValidationError('Izoh majburiy, uzunligi 4000 belgigacha.')
    files = prepare_evidence(uploads)
    from customers.models import Customer
    from orders.models import Order
    with transaction.atomic():
        customer_id = LoyaltyAccount.objects.values_list('customer_id', flat=True).get(pk=account_id)
        Customer.objects.select_for_update().get(pk=customer_id)
        account = LoyaltyAccount.objects.select_for_update().get(pk=account_id)
        original = None
        if reversal_id is not None:
            original = ManualAdjustment.objects.select_related('ledger').get(pk=reversal_id)
            if original.ledger.account_id != account.pk or original.reverses_id:
                raise ValidationError('Faqat shu hisobning asl qo‘lda o‘zgarishini bekor qilish mumkin.')
            from core.currency import ledger_amount
            amount = -ledger_amount(original.ledger,account.currency)
            order_id = original.ledger.order_id
            reason = 'reversal'
        else:
            amount = exact_amount(amount)
            if reason not in dict(ManualAdjustment.REASONS) or reason == 'reversal':
                raise ValidationError('Sababni tanlang.')
        order = None
        if order_id:
            try:
                order = Order.objects.get(pk=order_id, customer_id=customer_id)
            except (Order.DoesNotExist, ValueError, TypeError) as exc:
                raise ValidationError('Buyurtma shu mijozga tegishli bo‘lishi kerak.') from exc
        if reason in ManualAdjustment.ORDER_REQUIRED and order is None:
            raise ValidationError('Tanlangan sabab uchun buyurtma majburiy.')
        payload = dict(account=account.pk, operator=operator.pk, amount=str(amount),
                       reason=reason, note=note, order=order.pk if order else None,
                       reversal=original.pk if original else None,
                       files=[{k: f[k] for k in ('filename', 'size', 'sha256')} for f in files])
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        previous = ManualAdjustment.objects.filter(idempotency_key=key).first()
        if previous:
            if previous.request_hash != digest:
                raise ValidationError('Bu kalit boshqa operatsiyada ishlatilgan. Formani yangilang.')
            return previous
        if account.status != 'active':
            raise ValidationError('Bloklangan hisob balansini o‘zgartirib bo‘lmaydi.')
        if original and (ManualAdjustment.objects.filter(reverses=original).exists()
                         or LoyaltyLedger.objects.filter(reversal_of=original.ledger).exists()):
            raise ValidationError('Bu o‘zgarish allaqachon bekor qilingan.')
        if account.balance + amount < 0 or account.balance + amount > MAX_AMOUNT:
            raise ValidationError('Balans yetarli emas yoki maksimal qiymatdan oshadi.')
        entry = post_entry(account, 'REVERSAL' if original else 'ADJUSTMENT', amount,
                           'manual:' + str(key), order=order,
                           description='Qo‘lda o‘zgarish bekor qilindi' if original else 'Balans qo‘lda o‘zgartirildi',
                           reversal_of=original.ledger if original else None,currency=account.currency)
        adjustment = ManualAdjustment.objects.create(
            ledger=entry, operator=operator, operator_name=operator.get_username(),
            reason=reason, note=note, idempotency_key=key, request_hash=digest, reverses=original)
        for file in files:
            AdjustmentEvidence.objects.create(adjustment=adjustment, **file)
        return adjustment
