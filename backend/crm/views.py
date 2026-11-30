from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from .models import CRMImportBatch, CRMCustomerRow


@staff_member_required
def crm_workspace_list(request):
    batches = CRMImportBatch.objects.annotate(
        talked_count=Count("rows", filter=Q(rows__status__in=[
            CRMCustomerRow.STATUS_CONTACTED,
            CRMCustomerRow.STATUS_PROBLEM,
            CRMCustomerRow.STATUS_RESOLVED,
            CRMCustomerRow.STATUS_CLOSED,
        ])),
        problem_count=Count("rows", filter=Q(rows__status=CRMCustomerRow.STATUS_PROBLEM)),
        no_answer_count=Count("rows", filter=Q(rows__status=CRMCustomerRow.STATUS_NO_ANSWER)),
        closed_count=Count("rows", filter=Q(rows__status=CRMCustomerRow.STATUS_CLOSED)),
    ).order_by("-created_at")

    return render(request, "crm/workspace_list.html", {"batches": batches})


@staff_member_required
def crm_workspace(request, import_id):
    batch = get_object_or_404(CRMImportBatch, id=import_id)
    rows = CRMCustomerRow.objects.filter(import_batch=batch).order_by("id")

    stats = {
        "total": rows.count(),
        "talked": rows.filter(status__in=[
            CRMCustomerRow.STATUS_CONTACTED,
            CRMCustomerRow.STATUS_PROBLEM,
            CRMCustomerRow.STATUS_RESOLVED,
            CRMCustomerRow.STATUS_CLOSED,
        ]).count(),
        "new": rows.filter(status=CRMCustomerRow.STATUS_NEW).count(),
        "no_answer": rows.filter(status=CRMCustomerRow.STATUS_NO_ANSWER).count(),
        "problem": rows.filter(status=CRMCustomerRow.STATUS_PROBLEM).count(),
        "closed": rows.filter(status=CRMCustomerRow.STATUS_CLOSED).count(),
    }

    return render(request, "crm/workspace.html", {
        "batch": batch,
        "rows": rows,
        "stats": stats,
    })


@staff_member_required
@require_POST
def crm_row_update(request, row_id):
    row = get_object_or_404(CRMCustomerRow, id=row_id)
    field = request.POST.get("field")
    value = request.POST.get("value", "")

    allowed = {"status", "note"}
    if field not in allowed:
        return JsonResponse({"ok": False, "error": "Field ruxsat etilmagan"}, status=400)

    setattr(row, field, value)

    if not row.responsible_id:
        row.responsible = request.user

    row.save(update_fields=[field, "responsible", "updated_at"])

    return JsonResponse({
        "ok": True,
        "responsible": row.responsible.get_username() if row.responsible else "",
    })
