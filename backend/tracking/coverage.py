from .models import AnalyticsCoverage

def covers(metric, start):
    beginning = AnalyticsCoverage.objects.filter(metric=metric).values_list('available_from', flat=True).first()
    return beginning is not None and start >= beginning
