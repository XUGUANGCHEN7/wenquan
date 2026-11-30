from sqlalchemy import select


def test_set_zone_total_increases_and_decreases_to_exact_count(client, db, frontdesk_headers, member_headers):
    path = '/api/v1/operations/lockers/total'
    assert client.put(path, headers=member_headers, json={'zone': 'MALE', 'total': 100}).status_code == 403
    original_ids = {}
    for total in (100, 100, 50, 100, 52, 0):
        response = client.put(path, headers=frontdesk_headers, json={'zone': 'MALE', 'total': total})
        assert response.status_code == 200, response.text
        assert response.json()['total'] == total
        rows = client.get('/api/v1/operations/access/overview', headers=frontdesk_headers).json()['lockers']
        assert len([row for row in rows if row['zone'] == 'MALE']) == total
        assert len([row for row in rows if row['zone'] == 'FEMALE']) == 30
        male = {row['number']: row['id'] for row in rows if row['zone'] == 'MALE'}
        assert set(male) == {f'M{i:03}' for i in range(1, total + 1)}
        if not original_ids:
            original_ids = male
        assert all(original_ids[number] == row_id for number, row_id in male.items())
    from app.modules.access.models import Locker
    all_rows = db.scalars(select(Locker)).all()
    assert len({row.number for row in all_rows}) == len(all_rows)
    assert any(not row.active for row in all_rows)


def test_reduce_total_rejects_occupied_high_numbers_without_partial_changes(client, db, frontdesk_headers):
    path = '/api/v1/operations/lockers/total'
    client.put(path, headers=frontdesk_headers, json={'zone': 'MALE', 'total': 3})
    from app.modules.access.models import Locker
    locker = db.scalar(select(Locker).where(Locker.number == 'M002'))
    locker.status = 'IN_USE'
    db.commit()
    response = client.put(path, headers=frontdesk_headers, json={'zone': 'MALE', 'total': 1})
    assert response.status_code == 409
    assert 'M002' in response.text
    db.expire_all()
    assert len(db.scalars(select(Locker).where(Locker.active.is_(True), Locker.zone == 'MALE')).all()) == 3


def test_disabled_lockers_count_towards_total_and_can_be_removed(client, db, frontdesk_headers):
    path = '/api/v1/operations/lockers/total'
    client.put(path, headers=frontdesk_headers, json={'zone': 'MALE', 'total': 2})
    from app.modules.access.models import Locker
    locker = db.scalar(select(Locker).where(Locker.number == 'M002'))
    assert client.put(f'/api/v1/operations/lockers/{locker.id}/enabled', headers=frontdesk_headers, json={'enabled': False}).status_code == 200
    assert client.put(path, headers=frontdesk_headers, json={'zone': 'MALE', 'total': 2}).json()['added'] == 0
    response = client.put(path, headers=frontdesk_headers, json={'zone': 'MALE', 'total': 1})
    assert response.status_code == 200
    assert response.json()['removed'] == 1
    db.refresh(locker)
    assert not locker.active


def test_total_validates_zone_and_count(client, frontdesk_headers):
    for payload in ({'zone': 'UNASSIGNED', 'total': 10}, {'zone': 'MALE', 'total': -1}, {'zone': 'MALE', 'total': 5001}, {'zone': 'MALE', 'total': 1.5}):
        assert client.put('/api/v1/operations/lockers/total', headers=frontdesk_headers, json=payload).status_code == 422


def test_same_total_repairs_missing_numbers_and_removes_numbers_outside_range(client, db, frontdesk_headers):
    from app.modules.access.models import Locker
    db.add_all([Locker(id=f'gap-{i}', number=f'M{i:03}', zone='MALE') for i in (1, 3, 100)])
    db.commit()
    response = client.put('/api/v1/operations/lockers/total', headers=frontdesk_headers, json={'zone': 'MALE', 'total': 3})
    assert response.status_code == 200, response.text
    rows = client.get('/api/v1/operations/access/overview', headers=frontdesk_headers).json()['lockers']
    assert {row['number'] for row in rows if row['zone'] == 'MALE'} == {'M001', 'M002', 'M003'}


def test_female_range_keeps_original_numbers_and_restores_disabled_state(client, db, frontdesk_headers):
    from app.modules.access.models import Locker
    original = db.get(Locker, 'locker-030')
    original.status = 'DISABLED'
    db.commit()
    for total in (100, 20, 100):
        response = client.put('/api/v1/operations/lockers/total', headers=frontdesk_headers, json={'zone': 'FEMALE', 'total': total})
        assert response.status_code == 200, response.text
        rows = client.get('/api/v1/operations/access/overview', headers=frontdesk_headers).json()['lockers']
        female = [row for row in rows if row['zone'] == 'FEMALE']
        assert {int(row['number'].lstrip('F')) for row in female} == set(range(1, total + 1))
        assert len(female) == total
    db.refresh(original)
    assert original.active and original.number == '030' and original.status == 'DISABLED'


def test_range_does_not_take_a_number_from_another_zone(client, db, frontdesk_headers):
    from app.modules.access.models import Locker
    db.add(Locker(id='moved-m001', number='M001', zone='FEMALE', status='IN_USE'))
    db.commit()
    response = client.put('/api/v1/operations/lockers/total', headers=frontdesk_headers, json={'zone': 'MALE', 'total': 2})
    assert response.status_code == 409
    db.expire_all()
    row = db.get(Locker, 'moved-m001')
    assert row.active and row.zone == 'FEMALE' and row.status == 'IN_USE'
    assert not db.scalars(select(Locker).where(Locker.active.is_(True), Locker.zone == 'MALE')).all()
