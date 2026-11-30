from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('products', '0023_homecategorysettings')]
    operations = [
        migrations.AddField(
            model_name='category', name='product_grid_columns',
            field=models.PositiveSmallIntegerField(
                'Mahsulotlar joylashuvi', choices=[(2, '2 ustun'), (3, '3 ustun')], default=3,
                help_text='Mini App’da shu kategoriya ichidagi mahsulotlar bir qatorda nechta ko‘rsatilishi.',
            ),
        ),
        migrations.AddConstraint(
            model_name='category',
            constraint=models.CheckConstraint(condition=models.Q(product_grid_columns__in=[2, 3]), name='category_product_grid_columns_valid'),
        ),
    ]
