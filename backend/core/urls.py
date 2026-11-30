from django.contrib import admin
from django.urls import path
from debts.miniapp_api import MiniAppDebtsAPIView
from django.conf import settings
from django.conf.urls.static import static
from crm.views import crm_workspace_list, crm_workspace, crm_row_update

from django.urls import include

urlpatterns = [
    path("catalog/", include("products.public_catalog")),
    path("admin/web-catalog/", include("stores.web_catalog_admin")),
    path("admin/purchase-history/", include("core.purchase_history_admin")),
    path("admin/dashboard/", include("core.dashboard_admin")),
    path("api/loyalty/", include("loyalty.urls")),
    path("admin/lototron-panel/", include("lototron.urls")),
    path("api/mobile/v1/", include("mobile_api.urls")),
    path("api/miniapp/debts/", MiniAppDebtsAPIView.as_view(), name="miniapp-debts"),
    path("crm/", include("crm.urls")),
    path("assortment/", include("assortment.urls")),
    path("api/reports/", include("reports.urls")),
    path("api/tracking/", include("tracking.urls")),
    path("admin/crm-workspace/", crm_workspace_list, name="crm_workspace_list"),
    path("admin/crm-workspace/<int:import_id>/", crm_workspace, name="crm_workspace"),
    path("admin/crm-row/<int:row_id>/update/", crm_row_update, name="crm_row_update"),
    path("admin/", admin.site.urls),
    path("api/", include("customers.urls")),
    path("api/", include("products.urls")),
    path("api/", include("cart.urls")),
    path("api/", include("orders.urls")),
    path("api/", include("notifications.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
