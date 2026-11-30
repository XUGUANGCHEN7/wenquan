import pytest

from test_batch_ticket_verification import make_order


def test_disabled_locker_remains_visible_cannot_be_assigned_and_can_be_enabled(client, db, frontdesk_headers, member_headers):
    from app.modules.access.models import Locker
    path = '/api/v1/operations/lockers/locker-001/enabled'
    assert client.put(path, headers=member_headers, json={'enabled': False}).status_code == 403
    for _ in range(2):
        response = client.put(path, headers=frontdesk_headers, json={'enabled': False})
        assert response.status_code == 200, response.text
        assert response.json()['status'] == 'DISABLED'
    rows = client.get('/api/v1/operations/access/overview', headers=frontdesk_headers).json()['lockers']
    assert next(row for row in rows if row['id'] == 'locker-001')['status'] == 'DISABLED'
    assert db.get(Locker, 'locker-001').active is True

    order, tickets = make_order(client, member_headers, 1)
    payload = {'order_no': order, 'ticket_nos': tickets, 'request_id': 'disabled-locker-assignment',
               'locker_assignments': {tickets[0]: 'locker-001'}}
    assert client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json=payload).status_code == 409
    for _ in range(2):
        response = client.put(path, headers=frontdesk_headers, json={'enabled': True})
        assert response.status_code == 200, response.text
        assert response.json()['status'] == 'FREE'
    assert client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json=payload).status_code == 200
    assert client.put(path, headers=frontdesk_headers, json={'enabled': False}).status_code == 409


@pytest.mark.parametrize('status', ['IN_USE', 'BOUND', 'RESERVED'])
def test_occupied_locker_cannot_change_enabled_state(client, db, frontdesk_headers, status):
    from app.modules.access.models import Locker
    locker = db.get(Locker, 'locker-001')
    locker.status = status
    db.commit()
    for enabled in (False, True):
        response = client.put('/api/v1/operations/lockers/locker-001/enabled', headers=frontdesk_headers, json={'enabled': enabled})
        assert response.status_code == 409
    db.refresh(locker)
    assert locker.status == status


def test_disabled_locker_can_be_deleted_but_not_restored_after_deletion(client, frontdesk_headers):
    path = '/api/v1/operations/lockers/locker-001'
    assert client.put(path + '/enabled', headers=frontdesk_headers, json={'enabled': False}).status_code == 200
    assert client.delete(path, headers=frontdesk_headers).status_code == 200
    assert client.put(path + '/enabled', headers=frontdesk_headers, json={'enabled': True}).status_code == 404
