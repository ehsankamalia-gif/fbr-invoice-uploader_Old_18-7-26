"""Authority letter requests from credit customers."""

from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.response import Response

from .api_auth import CustomerSessionAuthentication
from .api_permissions import HasAnyPortalPermission, IsCustomer
from .authority_letter_request_service import (
    create_request, credit_bikes_for, list_admin_requests, list_customer_requests,
    mark_issued, mark_issued_for_chassis, mark_seen, requested_chassis_for, unread_count,
)

_ADMIN = HasAnyPortalPermission('view_print_document', 'view_sales')


@api_view(['GET', 'POST'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_authority_letter_requests_view(request):
    customer = request.user.customer
    if request.method == 'GET':
        return Response({
            'customer': {
                'id': customer.id,
                'name': customer.name or '',
                'father_name': customer.father_name or '',
                'address': customer.address or '',
                'phone': customer.phone or '',
            },
            'bikes': credit_bikes_for(customer.id),
            'requests': list_customer_requests(customer.id),
            'requested_chassis': requested_chassis_for(customer.id),
        })
    try:
        row = create_request(customer, request.data or {})
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    return Response({
        'request': row,
        'message': f"Request sent for {row['chassis_number']}. The office will issue the authority letter.",
        'requests': list_customer_requests(customer.id),
        'requested_chassis': requested_chassis_for(customer.id),
    }, status=201)


@api_view(['GET'])
@permission_classes([_ADMIN])
def admin_authority_letter_unread_view(request):
    return Response({'unread': unread_count()})


@api_view(['GET'])
@permission_classes([_ADMIN])
def admin_authority_letter_requests_view(request):
    mark_seen()
    return Response({
        'requests': list_admin_requests(),
        'unread': unread_count(),
    })


@api_view(['POST'])
@permission_classes([_ADMIN])
def admin_authority_letter_issue_view(request, pk):
    try:
        row = mark_issued(pk, getattr(getattr(request, 'user', None), 'id', None))
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    return Response({'request': row, 'unread': unread_count()})


@api_view(['POST'])
@permission_classes([_ADMIN])
def admin_authority_letter_issue_by_chassis_view(request):
    data = request.data if isinstance(request.data, dict) else {}
    chassis = data.get('chassis') or request.GET.get('chassis') or ''
    try:
        row = mark_issued_for_chassis(chassis, getattr(getattr(request, 'user', None), 'id', None))
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    return Response({'request': row, 'unread': unread_count()})
