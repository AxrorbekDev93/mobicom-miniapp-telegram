"""Register under the existing Unfold customer group after Django app setup.
Keep navigation a list: other existing admin modules append their own entries.
"""
from django.urls import reverse_lazy


def install_first_purchase_navigation(config):
    groups = config.get('SIDEBAR', {}).get('navigation', [])
    for group in groups:
        if str(group.get('title', '')) != 'Mijozlar':
            continue
        if any(item.get('first_purchase_group') for item in group['items']):
            return
        progress = reverse_lazy('admin:customers_firstpurchaseprogress_changelist')
        usage = reverse_lazy('admin:customers_firstpurchaseusage_changelist')
        group['items'].append({
            'title': 'Birinchi 3 xarid — 3% chegirma', 'icon': 'percent', 'first_purchase_group': True,
            'link': progress,
            'active': lambda r: r.path.startswith((str(progress), str(usage))),
            'permission': lambda r: r.user.has_perm('customers.view_firstpurchaseprogress') or r.user.has_perm('customers.view_firstpurchaseusage'),
            'items': [
                {'title': 'Mijozlar progressi', 'link': progress, 'permission': lambda r: r.user.has_perm('customers.view_firstpurchaseprogress')},
                {'title': 'Chegirma qo‘llangan buyurtmalar', 'link': usage, 'permission': lambda r: r.user.has_perm('customers.view_firstpurchaseusage')},
            ],
        })
        return
