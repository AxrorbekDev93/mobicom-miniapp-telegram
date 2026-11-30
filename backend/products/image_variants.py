"""Local MEDIA storage derivatives. Never writes original files or database rows."""
import fcntl
import hashlib
import logging
import os
import shutil
import tempfile
import time
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageOps

log = logging.getLogger(__name__)
SIZES = (300, 800)
VERSION = 'v1-q82'


def source_path(field):
    # Deliberately reject remote storage; never fetch arbitrary image_url URLs.
    root = Path(settings.MEDIA_ROOT).resolve()
    path = Path(field.path).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError('Image outside MEDIA_ROOT')
    return path


@lru_cache(maxsize=8192)
def _digest(path, size, mtime_ns, ctime_ns):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def paths_for(field):
    path = source_path(field)
    stat = path.stat()
    digest = _digest(str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    identity = hashlib.sha256((field.name + ':' + digest).encode()).hexdigest()
    base = Path('product_variants') / VERSION / identity[:2] / identity
    return path, {size: base / f'{size}.webp' for size in SIZES}


def optimize(field, dry_run=False):
    started = time.monotonic()
    source, names = paths_for(field)
    root = Path(settings.MEDIA_ROOT).resolve()
    if source.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp'):
        return {'status': 'unsupported', 'source': field.name}
    result = {'source': field.name, 'original_bytes': source.stat().st_size,
              'variants': {}, 'status': 'skipped'}
    if dry_run:
        result['status'] = 'dry_run'
        return result
    directory = (root / names[300]).parent
    directory.mkdir(parents=True, exist_ok=True)
    # Lock on stable inode: never unlink this lock while other workers may wait.
    with open(directory / '.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        missing = [size for size, name in names.items() if not (root / name).is_file()]
        if missing:
            if shutil.disk_usage(root).free < 1024**3 + 16*1024**2:
                raise OSError('WebP optimization paused: preserve 1 GiB free disk space')
            with Image.open(source) as original:
                if getattr(original, 'is_animated', False):
                    return {**result, 'status': 'animated_skipped'}
                image = ImageOps.exif_transpose(original)
                image = image.convert('RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB')
                result['original_dimensions'] = list(image.size)
                for size in missing:
                    variant = image.copy()
                    variant.thumbnail((size, size), Image.Resampling.LANCZOS)
                    target = root / names[size]
                    fd, temporary = tempfile.mkstemp(dir=directory, suffix='.tmp')
                    try:
                        with os.fdopen(fd, 'wb') as stream:
                            variant.save(stream, 'WEBP', quality=82, method=6)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.chmod(temporary, 0o644)
                        os.replace(temporary, target)
                    finally:
                        if os.path.exists(temporary):
                            os.unlink(temporary)
            result['status'] = 'converted'
        for size, name in names.items():
            result['variants'][str(size)] = {'name': str(name), 'bytes': (root / name).stat().st_size}
    result['elapsed_ms'] = round((time.monotonic() - started) * 1000, 2)
    log.info('product_image_optimization %s', result)
    return result


def variant_urls(field, request=None):
    """Read-only lookup; never convert during an API request."""
    if not field:
        return {}
    try:
        _, names = paths_for(field)
        root = Path(settings.MEDIA_ROOT)
        urls = {}
        for size, name in names.items():
            if (root / name).is_file():
                url = settings.MEDIA_URL.rstrip('/') + '/' + name.as_posix()
                urls[str(size)] = request.build_absolute_uri(url) if request else url
        return urls
    except (OSError, ValueError, NotImplementedError):
        log.warning('product_image_lookup_failed source=%s', field.name, exc_info=True)
        return {}
