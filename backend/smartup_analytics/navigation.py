from django.urls import reverse_lazy
from copy import deepcopy


def is_active(request):
    match = request.resolver_match
    return bool(match and match.namespace == 'admin' and match.url_name in (
        'smartup_analytics_orderchanges_changelist',
        'smartup_analytics_orderchanges_detail',
        'smartup_analytics_manual_link',
    ))


def can_view(request):
    return request.user.is_active and request.user.is_staff and (
        request.user.is_superuser or request.user.has_perm('smartup_analytics.view_orderchanges'))


def navigation_section():
    return {'title':'Smartup analitika', 'separator':True, 'collapsible':True, 'items':[{
        'title':'Buyurtma o‘zgarishlari', 'icon':'difference',
        'link':reverse_lazy('admin:smartup_analytics_orderchanges_changelist'),
        'permission':can_view, 'active':is_active}]}


def integrate_navigation(config):
    """Append once to the existing Unfold configuration; preserve all other groups."""
    config = deepcopy(config)
    groups = config.setdefault('SIDEBAR', {}).setdefault('navigation', [])
    if not any(item.get('permission') is can_view for group in groups for item in group.get('items', [])):
        groups.append(navigation_section())
    return config
