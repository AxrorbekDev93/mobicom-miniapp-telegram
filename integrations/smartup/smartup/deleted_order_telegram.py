"""Best-effort cleanup after verified Smartup deleted evidence; no money writes."""
import logging
logger = logging.getLogger(__name__)


def cleanup_deleted_order_message(reconciliation):
    try:
        from orders.models import Order
        from notifications.services import delete_sale_group_order_message
        order = Order.objects.get(pk=reconciliation.contract['order_id'],
                                  order_number=reconciliation.contract['order_number'])
        if order.smartup_restore_hold: return False
        success = delete_sale_group_order_message(order)
        logger.log(logging.INFO if success else logging.WARNING,
                   'smartup_deleted_telegram_cleanup reconciliation=%s order=%s success=%s',
                   reconciliation.pk, order.order_number, success)
        return success
    except Exception as exc:
        logger.warning('smartup_deleted_telegram_cleanup_failed reconciliation=%s error_type=%s',
                       reconciliation.pk, type(exc).__name__)
        return False
