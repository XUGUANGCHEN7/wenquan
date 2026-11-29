def create_items(client, headers, merchant_id='merchant-spring'):
    ids = []
    for name, category in [('甲', 'A'), ('乙', 'B'), ('丙', 'A')]:
        response = client.post('/api/v1/admin/menu-items', headers=headers,
                               json={'merchant_id': merchant_id, 'name': name,
                                     'category': category, 'price_cents': 100})
        assert response.status_code == 201
        ids.append(response.json()['id'])
    return ids


def test_menu_order_persists_for_admin_and_dining_and_new_items_append(client, admin_headers, db):
    from app.modules.dining.models import MenuItem
    from app.modules.payments.models import AuditEvent
    from sqlalchemy import select
    ids = create_items(client, admin_headers)
    rows = client.get('/api/v1/admin/menu-items', headers=admin_headers).json()
    original = [row['id'] for row in rows if row['merchant_id'] == 'merchant-spring']
    desired = list(reversed(original))
    response = client.put('/api/v1/admin/merchants/merchant-spring/menu-order',
                          headers=admin_headers, json={'item_ids': desired})
    assert response.status_code == 200
    assert response.json()['item_ids'] == desired
    for route, headers in [('/api/v1/admin/menu-items', admin_headers), ('/api/v1/dining/menu', {})]:
        rows = client.get(route, headers=headers).json()
        assert [row['id'] for row in rows if row['merchant_id'] == 'merchant-spring'] == desired
    db.expire_all()
    assert [db.get(MenuItem, item_id).sort_order for item_id in desired] == list(range(len(desired)))
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == 'MENU_ORDER_UPDATED'))
    new_ids = create_items(client, admin_headers)
    rows = client.get('/api/v1/dining/menu?merchant_id=merchant-spring').json()
    assert [row['id'] for row in rows] == desired + new_ids


def test_menu_order_rejects_duplicate_missing_and_foreign_items_atomically(client, admin_headers):
    ids = create_items(client, admin_headers)
    rows = client.get('/api/v1/dining/menu?merchant_id=merchant-spring').json()
    original = [row['id'] for row in rows]
    route = '/api/v1/admin/merchants/merchant-spring/menu-order'
    for invalid in [original[:-1], original + [ids[0]], original[:-1] + ['foreign-item']]:
        response = client.put(route, headers=admin_headers, json={'item_ids': invalid})
        assert response.status_code == 409
        assert [row['id'] for row in client.get('/api/v1/dining/menu?merchant_id=merchant-spring').json()] == original


def test_menu_order_requires_admin_and_existing_merchant(client, admin_headers, merchant_headers):
    route = '/api/v1/admin/merchants/missing/menu-order'
    assert client.put(route, json={'item_ids': []}).status_code == 401
    assert client.put(route, headers=merchant_headers, json={'item_ids': []}).status_code == 403
    assert client.put(route, headers=admin_headers, json={'item_ids': []}).status_code == 404
