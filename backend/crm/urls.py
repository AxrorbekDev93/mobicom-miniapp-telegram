from django.urls import path
from .views import crm_workspace_list, crm_workspace, crm_row_update

urlpatterns = [
    path("workspace/", crm_workspace_list, name="crm_workspace_list"),
    path("workspace/<int:import_id>/", crm_workspace, name="crm_workspace"),
    path("row/<int:row_id>/update/", crm_row_update, name="crm_row_update"),
]
