import json
import time
from collections import Counter
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from products.models import Product
from products.image_variants import optimize


class Command(BaseCommand):
    help = 'Create WebP derivatives only; default pilot limit 50. Resume with --after-id.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=50)
        parser.add_argument('--batch-size', type=int, default=25)
        parser.add_argument('--after-id', type=int, default=0)
        parser.add_argument('--all', action='store_true', dest='all_images')
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument('--report', required=True, help='Append-only JSONL path, outside original images')
        parser.add_argument('--pause', type=float, default=0.05)

    def handle(self, *args, **options):
        if options['limit'] < 1 or options['batch_size'] < 1 or options['pause'] < 0 or options['after_id'] < 0:
            raise CommandError('limit/batch-size must be positive; pause/after-id nonnegative')
        # Explicit --all is an operator guard, never scheduled automatically.
        limit = None if options['all_images'] else options['limit']
        report = Path(options['report'])
        from django.conf import settings
        if report.resolve().is_relative_to(Path(settings.MEDIA_ROOT).resolve()):
            raise CommandError('Report must be outside MEDIA_ROOT')
        report.parent.mkdir(parents=True, exist_ok=True)
        counts = Counter()
        processed, cursor = 0, options['after_id']
        original_bytes = 0
        variant_bytes = Counter()
        started = time.monotonic()
        with report.open('a', buffering=1) as output:
            while limit is None or processed < limit:
                take = options['batch_size'] if limit is None else min(options['batch_size'], limit - processed)
                rows = list(Product.objects.filter(pk__gt=cursor).exclude(image='').exclude(image__isnull=True).only('pk', 'image').order_by('pk')[:take])
                if not rows:
                    break
                for product in rows:
                    cursor = product.pk
                    try:
                        result = optimize(product.image, dry_run=options['dry_run'])
                    except Exception as exc:
                        result = {'status': 'error', 'source': product.image.name, 'error': str(exc)}
                        self.stderr.write(f'Image {cursor}: {exc}')
                    result['product_id'] = cursor
                    counts[result['status']] += 1
                    original_bytes += result.get('original_bytes', 0)
                    for size, item in result.get('variants', {}).items():
                        variant_bytes[size] += item['bytes']
                    output.write(json.dumps(result) + '\n')
                    processed += 1
                output.flush()
                time.sleep(options['pause'])
            summary = {'type': 'summary', 'counts': dict(counts), 'processed': processed,
                       'last_id': cursor, 'original_bytes': original_bytes,
                       'variant_bytes': dict(variant_bytes), 'elapsed_seconds': round(time.monotonic()-started, 3)}
            output.write(json.dumps(summary) + '\n')
        self.stdout.write(json.dumps(summary))
        if counts['error']:
            raise CommandError(f'{counts["error"]} images failed; inspect report, rerun idempotently')
