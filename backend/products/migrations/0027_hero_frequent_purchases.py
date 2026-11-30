from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('products','0026_seed_home_promotions')]
    operations=[
        migrations.RemoveConstraint(model_name='homeherobanner',name='hero_destination_valid'),
        migrations.AlterField(model_name='homeherobanner',name='destination_type',field=models.CharField(
            'Bosilganda',max_length=8,default='none',choices=[('none','Hech qayerga'),('product','Mahsulotga'),('category','Kategoriyaga'),('frequent','Ko‘p xarid qilganlarim')],
        )),
        migrations.AddConstraint(model_name='homeherobanner',constraint=models.CheckConstraint(
            condition=models.Q(destination_type__in=['none','frequent'],destination_product__isnull=True,destination_category__isnull=True)|models.Q(destination_type='product',destination_product__isnull=False,destination_category__isnull=True)|models.Q(destination_type='category',destination_product__isnull=True,destination_category__isnull=False),
            name='hero_destination_valid',
        )),
    ]
