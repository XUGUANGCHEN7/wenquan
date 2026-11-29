def test_merchant_order_persists_and_filters_inactive_without_changing_order(client, admin_headers, db):
    from sqlalchemy import select
    from app.modules.payments.models import AuditEvent
    from app.modules.dining.models import Merchant
    created = []
    for name, active in [('甲店', True), ('乙店', False), ('丙店', True)]:
        response = client.post('/api/v1/admin/merchants', headers=admin_headers,
                               json={'name': name, 'active': active})
        created.append(response.json()['id'])
    original = [row['id'] for row in client.get('/api/v1/admin/merchants', headers=admin_headers).json()]
    desired = list(reversed(original))
    response = client.put('/api/v1/admin/merchants/order', headers=admin_headers,
                          json={'merchant_ids': desired})
    assert response.status_code == 200
    assert response.json()['merchant_ids'] == desired
    db.expire_all()
    assert [db.get(Merchant, key).sort_order for key in desired] == list(range(len(desired)))
    admin_rows = client.get('/api/v1/admin/merchants', headers=admin_headers).json()
    assert [row['id'] for row in admin_rows] == desired
    assert [row['id'] for row in client.get('/api/v1/dining/merchants').json()] == [
        row['id'] for row in admin_rows if row['active']]
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == 'MERCHANT_ORDER_UPDATED'))
    new = client.post('/api/v1/admin/merchants', headers=admin_headers, json={'name': '新增店'}).json()
    assert [row['id'] for row in client.get('/api/v1/admin/merchants', headers=admin_headers).json()] == desired + [new['id']]
    client.patch(f'/api/v1/admin/merchants/{created[0]}', headers=admin_headers, json={'name': '改名店'})
    assert [row['id'] for row in client.get('/api/v1/admin/merchants', headers=admin_headers).json()] == desired + [new['id']]


def test_merchant_order_rejects_stale_or_duplicate_lists_and_requires_admin(client, admin_headers, merchant_headers):
    original = [row['id'] for row in client.get('/api/v1/admin/merchants', headers=admin_headers).json()]
    route = '/api/v1/admin/merchants/order'
    for invalid in [[], original + original, ['missing']]:
        response = client.put(route, headers=admin_headers, json={'merchant_ids': invalid})
        assert response.status_code == 409
        assert [row['id'] for row in client.get('/api/v1/admin/merchants', headers=admin_headers).json()] == original
    assert client.put(route, json={'merchant_ids': original}).status_code == 401
    assert client.put(route, headers=merchant_headers, json={'merchant_ids': original}).status_code == 403
