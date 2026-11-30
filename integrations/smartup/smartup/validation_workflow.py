"""Legacy validation audit compatibility; unsent orders are never auto-cancelled.

Historical audit rows are retained. Operator cancellations and Connector2 Deleted
processing use their existing independent order/financial hooks.
"""

def cancel_validation(job, code, report):
    return False


def dispatch_validation_outcomes(limit=25):
    # Do not dispatch obsolete automatic-cancellation notifications or cleanup.
    return None
