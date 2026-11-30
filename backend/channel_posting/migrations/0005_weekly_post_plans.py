from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('channel_posting', '0004_remove_telegramchannel_is_active_and_more')]
    operations = [
        migrations.CreateModel(name='WeeklyPostPlan', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('date', models.DateField(db_index=True, verbose_name='Post sanasi')),
            ('target_count', models.PositiveIntegerField(verbose_name='Kerakli mahsulotlar')),
            ('sent_at', models.DateTimeField(blank=True, null=True, verbose_name='Yuborilgan vaqt')),
            ('last_error', models.TextField(blank=True, verbose_name='Oxirgi xabar')),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('channel', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='channel_posting.telegramchannel', verbose_name='Kanal')),
            ('rule', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='channel_posting.postingrule', verbose_name='Post turi')),
            ('history', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='channel_posting.postinghistory')),
        ], options={'verbose_name':'Haftalik post rejasi','verbose_name_plural':'Haftalik post rejalari','ordering':['date','channel__name','rule__name']}),
        migrations.AddConstraint(model_name='weeklypostplan',constraint=models.UniqueConstraint(fields=('date','channel','rule'),name='unique_weekly_post_slot')),
        migrations.CreateModel(name='PlannedProduct', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('position', models.PositiveIntegerField(verbose_name='Tartib')),
            ('plan',models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,related_name='items',to='channel_posting.weeklypostplan',verbose_name='Reja')),
            ('product',models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,to='products.product',verbose_name='Mahsulot')),
        ],options={'verbose_name':'Haftalik post mahsuloti','verbose_name_plural':'Haftalik post mahsulotlari','ordering':['plan__date','plan_id','position']}),
        migrations.AddConstraint(model_name='plannedproduct',constraint=models.UniqueConstraint(fields=('plan','position'),name='unique_planned_position')),
        migrations.AddConstraint(model_name='plannedproduct',constraint=models.UniqueConstraint(fields=('plan','product'),name='unique_planned_product')),
    ]
