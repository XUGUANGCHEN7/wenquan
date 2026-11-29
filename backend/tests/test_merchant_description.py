def test_admin_can_save_subtitle_and_both_apis_return_it(client, admin_headers, db):
    from app.modules.dining.models import Merchant
    from app.modules.payments.models import AuditEvent
    from sqlalchemy import select

    response = client.post('/api/v1/admin/merchants', headers=admin_headers,
                           json={'name': '副标题商家', 'description': '  每日现炒 · 家常好味  '})
    assert response.status_code == 201
    merchant_id = response.json()['id']
    assert response.json()['description'] == '每日现炒 · 家常好味'
    updated = client.patch(f'/api/v1/admin/merchants/{merchant_id}', headers=admin_headers,
                           json={'name': '副标题商家', 'description': '招牌小炒 · 欢迎品尝'})
    assert updated.json()['description'] == '招牌小炒 · 欢迎品尝'
    db.expire_all()
    assert db.get(Merchant, merchant_id).description == '招牌小炒 · 欢迎品尝'
    for route, headers in [('/api/v1/admin/merchants', admin_headers), ('/api/v1/dining/merchants', {})]:
        entry = next(row for row in client.get(route, headers=headers).json() if row['id'] == merchant_id)
        assert entry['description'] == '招牌小炒 · 欢迎品尝'
    audit = db.scalar(select(AuditEvent).where(AuditEvent.entity_id == merchant_id,
                                              AuditEvent.action == 'MERCHANT_UPDATED'))
    assert '每日现炒' in audit.reason
    assert '招牌小炒' in audit.reason


def test_existing_catalog_default_and_omitted_subtitle_are_preserved(client, admin_headers, db):
    from app.modules.dining.configure_catalog import configure_catalog
    configure_catalog(db)
    db.commit()
    def subtitle():
        return next(row for row in client.get('/api/v1/dining/merchants').json()
                    if row['id'] == 'merchant-laoli')['description']
    assert subtitle() == '家常小炒 · 盖饭套餐'
    path = '/api/v1/admin/merchants/merchant-laoli'
    client.patch(path, headers=admin_headers, json={'name': '老李家常菜', 'description': '自定义副标题'})
    client.patch(path, headers=admin_headers, json={'name': '老李家常菜'})
    assert subtitle() == '自定义副标题'
    client.patch(path, headers=admin_headers, json={'name': '老李家常菜', 'description': '  '})
    assert subtitle() == '家常小炒 · 盖饭套餐'


def test_subtitle_length_and_role_are_validated(client, admin_headers, merchant_headers):
    payload = {'name': '商家', 'description': '字' * 101}
    assert client.post('/api/v1/admin/merchants', headers=admin_headers, json=payload).status_code == 422
    payload['description'] = '有效副标题'
    assert client.post('/api/v1/admin/merchants', headers=merchant_headers, json=payload).status_code == 403
