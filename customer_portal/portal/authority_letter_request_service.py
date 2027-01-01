"""Customer requests to issue an authority letter for a credit motorcycle."""

from django.utils import timezone

from .models import AuthorityLetterRequest


def serialize_request(row):
    return {
        'id': row.id,
        'customer_id': row.customer_id,
        'customer_account_name': row.customer_account_name or '',
        'chassis_number': row.chassis_number,
        'engine_number': row.engine_number or '',
        'name': row.name,
        'father_name': row.father_name or '',
        'address': row.address or '',
        'phone': row.phone or '',
        'status': row.status,
        'created_at': row.created_at,
        'seen_at': row.seen_at,
        'issued_at': row.issued_at,
        'unread': row.status == AuthorityLetterRequest.PENDING and row.seen_at is None,
    }


def credit_bikes_for(customer_id):
    from .api_views import _customer_purchased_motorcycles
    return _customer_purchased_motorcycles(customer_id)


def bike_for_chassis(customer_id, chassis):
    key = (chassis or '').strip().upper()
    if not key:
        return None
    for bike in credit_bikes_for(customer_id):
        if (bike.get('chassis') or '').strip().upper() == key:
            return bike
    return None


def list_customer_requests(customer_id):
    rows = AuthorityLetterRequest.objects.filter(customer_id=customer_id)[:50]
    return [serialize_request(row) for row in rows]


def requested_chassis_for(customer_id):
    seen = []
    for chassis in AuthorityLetterRequest.objects.filter(customer_id=customer_id).values_list('chassis_number', flat=True):
        key = (chassis or '').strip().upper()
        if key and key not in seen:
            seen.append(key)
    return seen


def list_admin_requests():
    return [serialize_request(row) for row in AuthorityLetterRequest.objects.all()[:200]]


def unread_count():
    return AuthorityLetterRequest.objects.filter(
        status=AuthorityLetterRequest.PENDING,
        seen_at__isnull=True,
    ).count()


def create_request(customer, data):
    if customer is None:
        raise ValueError('Sign in to request an authority letter.')
    chassis = (data.get('chassis_number') or data.get('chassis') or '').strip().upper()
    engine = (data.get('engine_number') or data.get('engine') or '').strip().upper()
    name = ''.join(ch for ch in (data.get('name') or '') if ch.isalpha() or ch.isspace()).strip().upper()
    father = ''.join(ch for ch in (data.get('father_name') or '') if ch.isalpha() or ch.isspace()).strip().upper()
    address = (data.get('address') or '').strip().upper()
    phone = ''.join(ch for ch in (data.get('phone') or '') if ch.isdigit())
    if not chassis:
        raise ValueError('Chassis number is required.')
    if not engine:
        raise ValueError('Engine number is required.')
    name_letters = sum(1 for ch in name if ch.isalpha())
    if name_letters == 0:
        raise ValueError('Name is required.')
    if name_letters < 3 or not all(ch.isalpha() or ch.isspace() for ch in name):
        raise ValueError('Name must be at least 3 letters.')
    father_letters = sum(1 for ch in father if ch.isalpha())
    if father_letters == 0:
        raise ValueError('Father name is required.')
    if father_letters < 3 or not all(ch.isalpha() or ch.isspace() for ch in father):
        raise ValueError('Father name must be at least 3 letters.')
    if not address:
        raise ValueError('Address is required.')
    if len(name) > 150 or len(father) > 150:
        raise ValueError('Name is too long.')
    if len(address) > 255:
        raise ValueError('Address is too long.')
    if phone and (len(phone) != 11 or not phone.startswith('03')):
        raise ValueError('Format must be 03XXXXXXXXX.')
    bike = bike_for_chassis(customer.id, chassis)
    if bike is None:
        raise ValueError('This chassis is not on your credit account.')
    already_sent = AuthorityLetterRequest.objects.filter(
        chassis_number__iexact=chassis,
    ).exists()
    if already_sent:
        raise ValueError(f'A request for {chassis} has already been sent. The same chassis cannot be requested again.')
    row = AuthorityLetterRequest(
        customer_id=customer.id,
        customer_account_name=(customer.name or '')[:100],
        chassis_number=chassis[:50],
        engine_number=engine[:50],
        name=name[:150],
        father_name=father[:150],
        address=address[:255],
        phone=phone[:20],
        status=AuthorityLetterRequest.PENDING,
        created_at=timezone.now(),
    )
    row.save()
    return serialize_request(row)


def mark_seen(request_id=None):
    now = timezone.now()
    qs = AuthorityLetterRequest.objects.filter(
        status=AuthorityLetterRequest.PENDING,
        seen_at__isnull=True,
    )
    if request_id is not None:
        qs = qs.filter(id=request_id)
    updated = qs.update(seen_at=now)
    return updated


def mark_issued(request_id, user_id=None):
    row = AuthorityLetterRequest.objects.filter(id=request_id).first()
    if row is None:
        raise ValueError('Request was not found.')
    if row.status == AuthorityLetterRequest.ISSUED:
        return serialize_request(row)
    now = timezone.now()
    row.status = AuthorityLetterRequest.ISSUED
    row.issued_at = now
    if row.seen_at is None:
        row.seen_at = now
    row.issued_by_id = user_id
    row.save(update_fields=['status', 'issued_at', 'seen_at', 'issued_by_id'])
    return serialize_request(row)


def mark_issued_for_chassis(chassis, user_id=None):
    key = (chassis or '').strip().upper()
    if not key:
        raise ValueError('Chassis number is required.')
    pending = (
        AuthorityLetterRequest.objects
        .filter(chassis_number__iexact=key, status=AuthorityLetterRequest.PENDING)
        .order_by('-created_at', '-id')
        .first()
    )
    if pending:
        return mark_issued(pending.id, user_id)
    latest = (
        AuthorityLetterRequest.objects
        .filter(chassis_number__iexact=key)
        .order_by('-created_at', '-id')
        .first()
    )
    if latest:
        return serialize_request(latest)
    raise ValueError('No authority letter request for that chassis.')
