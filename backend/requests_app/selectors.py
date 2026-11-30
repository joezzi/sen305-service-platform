from django.db.models import Count, Q
from .models import ServiceRequest

def service_request_list(*, user):
    qs = ServiceRequest.objects.select_related("requester", "category")
    if user.is_staff:
        return qs
    return qs.filter(requester=user)

def service_request_filter(*, user, status="", query=""):
    queryset = service_request_list(user=user)
    if status:
        queryset = queryset.filter(status=status)
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query) |
            Q(description__icontains=query) |
            Q(location__icontains=query)
        )
    return queryset

def service_request_get(*, user, request_id):
    return service_request_list(user=user).get(id=request_id)

def service_request_summary_counts(*, user):
    queryset = service_request_list(user=user)
    return queryset.aggregate(
        open_count=Count('id', filter=Q(status='OPEN')),
        assigned_count=Count('id', filter=Q(status='ASSIGNED')),
        resolved_count=Count('id', filter=Q(status='RESOLVED')),
    )