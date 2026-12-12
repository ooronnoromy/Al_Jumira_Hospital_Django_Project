"""Read-only public doctor search; no appointment or patient records are queried."""
from django.core.paginator import Paginator
from django.db.models import Count, F, Q

from .models import Doctor


SORTS = {
    'name': ('user__name', 'id'),
    'fee_low': ('fee', 'user__name', 'id'),
    'fee_high': ('-fee', 'user__name', 'id'),
}


def search_doctors(params):
    query = params.get('q', '').strip()[:100]
    specialty = params.get('specialty', '').strip()[:100]
    fee_text = params.get('max_fee', '').strip()[:12]
    max_fee = int(fee_text) if fee_text.isascii() and fee_text.isdecimal() else None
    if max_fee is not None and max_fee > 10_000_000:
        max_fee = None
    sort = params.get('sort', 'name')
    if sort not in SORTS:
        sort = 'name'
    public = Doctor.objects.filter(active=1, user__active=1)
    specialties = list(public.exclude(specialty='').values('specialty').annotate(total=Count('id')).order_by('specialty'))
    doctors = public
    if query:
        doctors = doctors.filter(Q(user__name__icontains=query) | Q(specialty__icontains=query) | Q(qualification__icontains=query))
    if specialty:
        doctors = doctors.filter(specialty=specialty)
    if max_fee is not None:
        doctors = doctors.filter(fee__lte=max_fee)
    rows = doctors.order_by(*SORTS[sort]).annotate(name=F('user__name')).values(
        'id', 'name', 'specialty', 'qualification', 'fee',
    )
    page = Paginator(rows, 12).get_page(params.get('page', '1'))
    return {'doctors': page.object_list, 'directory_page': page, 'query': query,
            'specialties': specialties, 'selected_specialty': specialty,
            'max_fee': '' if max_fee is None else str(max_fee), 'sort': sort,
            'has_filters': bool(query or specialty or max_fee is not None)}
