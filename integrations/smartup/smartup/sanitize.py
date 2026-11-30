import re

SENSITIVE = re.compile(r"cookie|session|password|token|authorization|secret|headers", re.I)
INLINE = re.compile(r"(?i)(JSESSIONID|password|token|authorization)\s*[=:]\s*[^\s;,]+")


def sanitize(value):
    if isinstance(value, dict):
        return {str(k): sanitize(v) for k, v in value.items() if not SENSITIVE.search(str(k))}
    if isinstance(value, (list, tuple)):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        return INLINE.sub("[YASHIRILGAN]", value)
    return value
