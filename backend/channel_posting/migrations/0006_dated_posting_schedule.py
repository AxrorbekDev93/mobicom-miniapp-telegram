from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('channel_posting', '0005_weekly_post_plans')]
    operations = [
        migrations.AddField(model_name='postingrule', name='scheduled_slots', field=models.JSONField(blank=True, default=list, verbose_name='Yuborish jadvali')),
        migrations.AlterField(model_name='postingrule', name='schedule_type', field=models.CharField(choices=[('manual', 'Faqat qo‘lda'), ('daily', 'Har kuni'), ('selected_days', 'Belgilangan kunlarda'), ('dated_times', 'Sana va bir nechta vaqt')], default='manual', max_length=30, verbose_name='Ishlash turi')),
        migrations.CreateModel(name='ScheduledPostingRun', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('scheduled_at', models.DateTimeField(verbose_name='Belgilangan vaqt')),
            ('status', models.CharField(choices=[('running', 'Yuborilmoqda'), ('sent', 'Yuborildi'), ('failed', 'Xato'), ('skipped', 'O‘tkazib yuborildi'), ('missed', 'Vaqti o‘tgan')], max_length=16, verbose_name='Holat')),
            ('results', models.JSONField(blank=True, default=list)),
            ('error', models.TextField(blank=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('finished_at', models.DateTimeField(blank=True, null=True)),
            ('rule', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='scheduled_runs', to='channel_posting.postingrule')),
        ], options={'ordering':['-scheduled_at']}),
        migrations.AddConstraint(model_name='scheduledpostingrun', constraint=models.UniqueConstraint(fields=('rule','scheduled_at'), name='unique_dated_posting_run')),
    ]
