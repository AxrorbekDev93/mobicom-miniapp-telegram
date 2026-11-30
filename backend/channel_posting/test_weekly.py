import io
import tempfile
from unittest.mock import patch, Mock
from datetime import timedelta
from PIL import Image
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from stores.models import Store, ProductStock
from products.models import Category, Product
from .models import TelegramChannel, PostingRule, WeeklyPostPlan, PlannedProduct, PostingHistory
from .planning import ensure_weekly_plans
from .day_product import prepare_album, send_day_product


class WeeklyPlanningTests(TestCase):
    def setUp(self):
        self.media = tempfile.TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(self.media.cleanup)
        from pricing.models import CurrencyConfiguration
        CurrencyConfiguration.objects.create(base_currency="USD")
        self.store = Store.objects.create(store_code='44', store_name='Test')
        self.category = Category.objects.create(name='Test', slug='test')
        self.channel = TelegramChannel.objects.create(name='Probniy', chat_id='-1003921480913', store=self.store)
        self.rule = PostingRule.objects.create(name='Kun', source_type='day_product', schedule_type='manual')
        self.rule.channels.add(self.channel)
        self.products = []
        for i in range(45):
            p = Product.objects.create(category=self.category, sap_id=f'TEST{i:03}', name=f'Product {i}',price_tashkent=10)
            ProductStock.objects.create(store=self.store, product=p, quantity=100-i)
            self.products.append(p)
        for product in self.products:
            product.image.save('fixture.png', self.image(), save=True)
        self.admin_user = get_user_model().objects.create_superuser('weeklyadmin', 'test@example.com', 'test-only')
        self.client.force_login(self.admin_user)

    def image(self):
        b = io.BytesIO()
        Image.new('RGB',(80,80),'red').save(b,'PNG')
        return SimpleUploadedFile('new.png',b.getvalue(),content_type='image/png')

    def test_stable_seven_days_and_no_duplicates(self):
        self.assertEqual(ensure_weekly_plans(),7)
        ids = list(PlannedProduct.objects.values_list('pk','product_id'))
        self.assertEqual(len(ids),42)
        self.assertEqual(len({p for _,p in ids}),42)
        self.assertEqual(ensure_weekly_plans(),0)
        self.assertEqual(ids,list(PlannedProduct.objects.values_list('pk','product_id')))
        self.assertEqual(self.rule.schedule_type,'manual')
        self.assertEqual(ensure_weekly_plans(timezone.localdate()+timedelta(days=1)),1)

    def test_upload_updates_catalog_and_all_rows(self):
        ensure_weekly_plans()
        item = PlannedProduct.objects.first()
        url = reverse('admin:channel_posting_plannedproduct_image',args=[item.pk])
        response=self.client.post(url,{'image':self.image()})
        self.assertEqual(response.status_code,302)
        item.product.refresh_from_db()
        self.assertTrue(item.product.image.name.startswith('products/post-'))
        from products.serializers import ProductSerializer
        self.assertIn(item.product.image.url,ProductSerializer().get_image_url(item.product))
        before=item.product.image.name
        response=self.client.post(url,{'image':SimpleUploadedFile('bad.png',b'not image')})
        self.assertEqual(response.status_code,200)
        item.product.refresh_from_db();self.assertEqual(item.product.image.name,before)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,302)

    def test_shortage_does_not_repeat(self):
        ProductStock.objects.exclude(product__in=self.products[:8]).update(quantity=0)
        ensure_weekly_plans()
        self.assertEqual(list(WeeklyPostPlan.objects.order_by('date').values_list('items__plan_id',flat=True)).count(None),5)
        self.assertEqual(PlannedProduct.objects.count(),8)

    def test_stock_drop_substitutes_without_sending(self):
        ensure_weekly_plans()
        plan=WeeklyPostPlan.objects.get(date=timezone.localdate())
        ids=list(plan.items.values_list('product_id',flat=True))
        ProductStock.objects.filter(product_id=ids[0]).update(quantity=0)
        with patch('channel_posting.day_product.requests.post') as post:
            ensure_weekly_plans()
        post.assert_not_called()
        self.assertEqual(plan.items.count(),6)
        self.assertNotIn(ids[0],list(plan.items.values_list('product_id',flat=True)))
        self.assertTrue(set(ids[1:]).issubset(set(plan.items.values_list('product_id',flat=True))))

    def test_uses_current_images_and_sends_once(self):
        ensure_weekly_plans()
        plan=WeeklyPostPlan.objects.get(date=timezone.localdate())
        for item in plan.items.select_related('product'):
            item.product.image.save('test.png',self.image(),save=True)
        with patch('channel_posting.day_product._get_bot_token',return_value='TEST'), patch('channel_posting.day_product.requests.post') as post:
            post.return_value.json.return_value={'ok':True,'result':[{'message_id':i} for i in range(6)]}
            result=send_day_product(self.rule)
            self.assertEqual(result[0]['status'],'sent')
            self.assertEqual(post.call_count,1)
            result=send_day_product(self.rule)
            self.assertEqual(result[0]['status'],'skipped')
            self.assertEqual(post.call_count,1)
        plan.refresh_from_db();self.assertIsNotNone(plan.sent_at)

    def test_admin_pages_and_direct_send_need_no_preview(self):
        ensure_weekly_plans()
        for name in ['weeklypostplan','plannedproduct']:
            response=self.client.get(reverse(f'admin:channel_posting_{name}_changelist'))
            self.assertEqual(response.status_code,200)
        with patch('channel_posting.day_product.send_day_product',return_value=[]) as send:
            response=self.client.post(reverse('admin:channel_posting_postingrule_send_now',args=[self.rule.pk]))
            self.assertEqual(response.status_code,302)
            send.assert_called_once()

    def test_upload_denies_staff_without_product_permission(self):
        ensure_weekly_plans()
        item=PlannedProduct.objects.first()
        user=get_user_model().objects.create_user('staffonly',password='test-only',is_staff=True)
        self.client.force_login(user)
        with patch('channel_posting.planning_admin.Product.objects.select_for_update') as write:
            response=self.client.post(reverse('admin:channel_posting_plannedproduct_image',args=[item.pk]),{'image':self.image()})
            self.assertEqual(response.status_code,403)
            write.assert_not_called()

    def test_shortage_can_be_filled_without_replacing_selection(self):
        ProductStock.objects.exclude(product__in=self.products[:8]).update(quantity=0)
        ensure_weekly_plans()
        original=list(PlannedProduct.objects.values_list('plan_id','position','product_id'))
        ProductStock.objects.update(quantity=100)
        ensure_weekly_plans()
        self.assertEqual(PlannedProduct.objects.count(),42)
        for plan,position,product in original:
            self.assertTrue(PlannedProduct.objects.filter(plan_id=plan,position=position,product_id=product).exists())

    def test_outlet_selection_requires_active_sale_and_correct_store(self):
        from sales.models import OutletSale
        from .planning import planning_stock
        self.rule.source_type='outlet_album';self.rule.save()
        OutletSale.objects.create(product=self.products[0],old_price=10,new_price=8,percent=20,currency='USD')
        OutletSale.objects.create(product=self.products[1],old_price=10,new_price=8,percent=20,currency='USD',is_active=False)
        ProductStock.objects.filter(product=self.products[2]).update(quantity=0)
        OutletSale.objects.create(product=self.products[2],old_price=10,new_price=8,percent=20,currency='USD')
        self.assertEqual(list(planning_stock(self.channel,self.rule).values_list('product_id',flat=True)),[self.products[0].pk])

    def test_new_arrivals_use_planned_date(self):
        from new_arrivals.models import NewArrival
        from .planning import planning_stock
        self.rule.source_type='new_product_album';self.rule.save()
        today=timezone.localdate()
        NewArrival.objects.create(product=self.products[0],status='active',start_date=today,end_date=today)
        NewArrival.objects.create(product=self.products[1],status='active',start_date=today+timedelta(days=1))
        self.assertEqual(list(planning_stock(self.channel,self.rule,today).values_list('product_id',flat=True)),[self.products[0].pk])
        self.assertEqual(list(planning_stock(self.channel,self.rule,today+timedelta(days=1)).values_list('product_id',flat=True)),[self.products[1].pk])

    def test_selected_days_preserved(self):
        from .planning import DAY_FIELDS
        self.rule.schedule_type='selected_days'
        for name in DAY_FIELDS:
            setattr(self.rule,name,False)
        setattr(self.rule,DAY_FIELDS[timezone.localdate().weekday()],True)
        self.rule.save()
        ensure_weekly_plans()
        self.assertEqual(WeeklyPostPlan.objects.count(),1)

    def test_missing_and_broken_images_are_replaced(self):
        ensure_weekly_plans()
        plan=WeeklyPostPlan.objects.get(date=timezone.localdate())
        original=list(plan.items.values_list('product_id',flat=True))
        Product.objects.filter(pk=original[0]).update(image='')
        Product.objects.filter(pk=original[1]).update(image='missing-file.png')
        with patch('channel_posting.day_product.requests.post') as post:
            ensure_weekly_plans()
        post.assert_not_called()
        remaining=set(plan.items.values_list('product_id',flat=True))
        self.assertEqual(len(remaining),6)
        self.assertFalse(remaining.intersection(original[:2]))
        self.assertTrue(set(original[2:]).issubset(remaining))
        self.assertEqual(PlannedProduct.objects.count(),42)
        self.assertEqual(len(set(PlannedProduct.objects.values_list('product_id',flat=True))),42)

    def test_missing_image_never_enters_new_plan(self):
        Product.objects.filter(pk=self.products[0].pk).update(image='')
        ensure_weekly_plans()
        self.assertFalse(PlannedProduct.objects.filter(product=self.products[0]).exists())

    def test_buxoro_and_orikzor_mapping(self):
        from .day_product import CHANNELS, stock_for
        self.assertEqual(CHANNELS['-1002080677261'][1],'80')
        self.assertEqual(CHANNELS['-1003756050444'][1],'44')
        self.channel.chat_id='-1003756050444'
        self.assertEqual(stock_for(self.channel).count(),45)
        self.channel.store.store_code='80'
        self.assertEqual(stock_for(self.channel).count(),0)

    def test_sent_plan_and_schedule_remain_unchanged(self):
        ensure_weekly_plans()
        plan=WeeklyPostPlan.objects.get(date=timezone.localdate())
        original=list(plan.items.values_list('position','product_id'))
        plan.sent_at=timezone.now()
        plan.save(update_fields=['sent_at'])
        Product.objects.filter(pk=original[0][1]).update(image='')
        schedule=list(PostingRule.objects.values())
        ensure_weekly_plans()
        self.assertEqual(original,list(plan.items.values_list('position','product_id')))
        self.assertEqual(schedule,list(PostingRule.objects.values()))
