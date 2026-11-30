from sqlalchemy import select

from test_batch_ticket_verification import make_order


def prepare_lockers(db):
    from app.modules.access.models import Locker
    for row in db.scalars(select(Locker)).all():
        row.status = 'DISABLED'
    db.get(Locker, 'locker-001').status = 'FREE'
    db.add_all([
        Locker(id='auto-m10', number='M010', zone='MALE'),
        Locker(id='auto-m2', number='M002', zone='MALE'),
        Locker(id='auto-m1', number='M001', zone='MALE', status='DISABLED'),
        Locker(id='auto-m3', number='M003', zone='MALE', active=False),
        Locker(id='auto-m4', number='M004', zone='MALE', status='IN_USE'),
    ])
    db.commit()


def test_choose_zones_rotates_past_occupied_numbers_and_replays_without_reallocation(client, db, member_headers, frontdesk_headers):
    from app.modules.access.models import Locker, ManualLockerUse
    prepare_lockers(db)
    order, tickets = make_order(client, member_headers, 3)
    zones = {tickets[0]: 'MALE', tickets[1]: 'MALE', tickets[2]: 'FEMALE'}
    payload = {'order_no': order, 'ticket_nos': tickets, 'request_id': 'auto-zones-success', 'locker_zones': zones}
    path = '/api/v1/operations/tickets/admit-batch'
    response = client.post(path, headers=frontdesk_headers, json=payload)
    assert response.status_code == 200, response.text
    result = response.json()
    male_tickets = sorted(tickets[:2])
    assert result['locker_allocations'][male_tickets[0]]['number'] == 'M010'
    assert result['locker_allocations'][male_tickets[1]]['number'] == 'M002'
    assert result['locker_allocations'][tickets[2]]['number'] == '001'
    assert result['locker_zones'] == zones
    assert len(set(result['locker_assignments'].values())) == 3
    db.expire_all()
    assert all(db.get(Locker, locker_id).status == 'IN_USE' for locker_id in result['locker_assignments'].values())
    assert client.post(path, headers=frontdesk_headers, json=payload).json() == result
    changed = {**payload, 'locker_zones': {**zones, tickets[0]: 'FEMALE'}}
    assert client.post(path, headers=frontdesk_headers, json=changed).status_code == 409
    use = db.scalar(select(ManualLockerUse).where(ManualLockerUse.locker_id == 'auto-m2'))
    assert client.post('/api/v1/operations/lockers/auto-m2/finish', headers=frontdesk_headers,
        json={'manual_use_id': use.id, 'reason': '人工确认结束'}).status_code == 200
    assert client.post(path, headers=frontdesk_headers, json=payload).json() == result
    db.refresh(db.get(Locker, 'auto-m2'))
    assert db.get(Locker, 'auto-m2').status == 'FREE'
    another_order, another_tickets = make_order(client, member_headers, 1)
    another = client.post(path, headers=frontdesk_headers, json={'order_no': another_order, 'ticket_nos': another_tickets,
        'request_id': 'auto-zones-next-guest', 'locker_zones': {another_tickets[0]: 'MALE'}})
    assert another.status_code == 200, another.text
    assert another.json()['locker_allocations'][another_tickets[0]]['number'] == 'M002'


def test_zone_shortage_does_not_admit_any_ticket_or_occupy_any_locker(client, db, member_headers, frontdesk_headers):
    from app.modules.access.models import Locker, ManualLockerUse
    prepare_lockers(db)
    order, tickets = make_order(client, member_headers, 2)
    response = client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json={
        'order_no': order, 'ticket_nos': tickets, 'request_id': 'auto-zone-shortage',
        'locker_zones': {ticket: 'FEMALE' for ticket in tickets}})
    assert response.status_code == 409, response.text
    assert response.json()['code'] == 'LOCKER_ZONE_FULL'
    assert '女柜区' in response.json()['message']
    detail = client.get(f'/api/v1/tickets/orders/{order}', headers=member_headers).json()
    assert all(ticket['status'] == 'UNUSED' for ticket in detail['tickets'])
    db.expire_all()
    assert db.get(Locker, 'locker-001').status == 'FREE'
    assert not db.scalars(select(ManualLockerUse)).all()


def test_zone_selection_must_match_selected_tickets_and_cannot_mix_manual_ids(client, member_headers, frontdesk_headers):
    order, tickets = make_order(client, member_headers, 2)
    base = {'order_no': order, 'ticket_nos': tickets, 'request_id': 'auto-zone-validation'}
    for extra in (
        {'locker_zones': {tickets[0]: 'MALE'}},
        {'locker_zones': {**{ticket: 'MALE' for ticket in tickets}, 'other-ticket': 'FEMALE'}},
        {'locker_zones': {ticket: 'UNASSIGNED' for ticket in tickets}},
        {'locker_zones': {ticket: 'MALE' for ticket in tickets}, 'locker_assignments': {tickets[0]: 'locker-001'}},
    ):
        response = client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json={**base, **extra})
        assert response.status_code == 422, response.text
    assert client.post('/api/v1/operations/tickets/admit-batch', headers=member_headers,
        json={**base, 'locker_zones': {ticket: 'MALE' for ticket in tickets}}).status_code == 403


def test_auto_allocation_orders_old_and_prefixed_female_numbers_numerically(client, db, member_headers, frontdesk_headers):
    from app.modules.access.models import Locker
    for row in db.scalars(select(Locker)).all():
        row.status = 'DISABLED'
    db.get(Locker, 'locker-003').status = 'FREE'
    db.add(Locker(id='female-prefix-2', number='F002', zone='FEMALE'))
    db.commit()
    order, tickets = make_order(client, member_headers, 1)
    response = client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json={
        'order_no': order, 'ticket_nos': tickets, 'request_id': 'auto-female-numeric-order', 'locker_zones': {tickets[0]: 'FEMALE'}})
    assert response.status_code == 200, response.text
    assert response.json()['locker_allocations'][tickets[0]]['number'] == 'F002'


def prepare_rotation(db):
    from app.modules.access.models import Locker
    for row in db.scalars(select(Locker)).all():
        row.status = 'DISABLED'
    for zone, prefix, count in [('MALE', 'M', 10), ('FEMALE', 'F', 3)]:
        for number in range(1, count + 1):
            db.add(Locker(id=f'rotate-{prefix}{number}', number=f'{prefix}{number:03d}', zone=zone,
                          status='IN_USE' if zone == 'MALE' and 2 <= number <= 6 else 'FREE'))
    db.commit()


def allocate(client, member_headers, frontdesk_headers, request_id, zones):
    order, tickets = make_order(client, member_headers, len(zones))
    payload = {'order_no': order, 'ticket_nos': tickets, 'request_id': request_id,
               'locker_zones': dict(zip(sorted(tickets), zones))}
    response = client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json=payload)
    return response, payload


def finish_allocation(client, db, frontdesk_headers, allocation):
    from app.modules.access.models import ManualLockerUse
    db.expire_all()
    use = db.scalar(select(ManualLockerUse).where(
        ManualLockerUse.locker_id == allocation['id'], ManualLockerUse.status == 'ACTIVE'))
    response = client.post(f"/api/v1/operations/lockers/{allocation['id']}/finish", headers=frontdesk_headers,
                           json={'manual_use_id': use.id, 'reason': '确认结束使用'})
    assert response.status_code == 200, response.text


def allocated_numbers(response):
    assert response.status_code == 200, response.text
    return [value['number'] for _, value in sorted(response.json()['locker_allocations'].items())]


def test_rotation_skips_earlier_free_lockers_persists_after_release_and_wraps(client, db, member_headers, frontdesk_headers):
    from app.modules.access.models import Locker
    prepare_rotation(db)
    first, payload = allocate(client, member_headers, frontdesk_headers, 'rotation-first', ['MALE'])
    assert allocated_numbers(first) == ['M007']  # 1 is free; 2–6 are occupied.
    finish_allocation(client, db, frontdesk_headers, next(iter(first.json()['locker_allocations'].values())))
    assert client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json=payload).json() == first.json()
    # Fresh API sessions must retain the cursor even after every occupied locker is released.
    for row in db.scalars(select(Locker).where(Locker.id.like('rotate-M%'))).all():
        row.status = 'FREE'
    db.get(Locker, 'rotate-M9').status = 'DISABLED'
    db.commit()
    second, _ = allocate(client, member_headers, frontdesk_headers, 'rotation-next', ['MALE', 'MALE', 'MALE'])
    assert allocated_numbers(second) == ['M008', 'M010', 'M001']


def test_rotation_cursors_are_independent_and_survive_deleted_last_locker(client, db, member_headers, frontdesk_headers):
    prepare_rotation(db)
    first, _ = allocate(client, member_headers, frontdesk_headers, 'rotation-zones-first', ['MALE', 'FEMALE'])
    assert allocated_numbers(first) == ['M007', 'F001']
    for allocation in first.json()['locker_allocations'].values():
        finish_allocation(client, db, frontdesk_headers, allocation)
    assert client.delete('/api/v1/operations/lockers/rotate-M7', headers=frontdesk_headers).status_code == 200
    second, _ = allocate(client, member_headers, frontdesk_headers, 'rotation-zones-next', ['MALE', 'FEMALE'])
    assert allocated_numbers(second) == ['M008', 'F002']


def test_failed_admission_does_not_advance_rotation(client, db, member_headers, frontdesk_headers, monkeypatch):
    from app.core.errors import ApiError
    from app.modules.tickets.service import TicketService
    prepare_rotation(db)
    first, _ = allocate(client, member_headers, frontdesk_headers, 'rotation-before-failure', ['MALE'])
    assert allocated_numbers(first) == ['M007']
    original = TicketService.admit
    calls = []

    def fail_second(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise ApiError(409, 'TEST_ADMISSION_FAILURE', '模拟核销失败')
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(TicketService, 'admit', fail_second)
        failed, payload = allocate(client, member_headers, frontdesk_headers, 'rotation-failure', ['MALE', 'MALE'])
    assert failed.status_code == 409, failed.text
    lookup = client.get(f"/api/v1/operations/orders/{payload['order_no']}", headers=frontdesk_headers).json()
    assert all(ticket['status'] == 'UNUSED' for ticket in lookup['tickets'])
    next_guest, _ = allocate(client, member_headers, frontdesk_headers, 'rotation-after-failure', ['MALE'])
    assert allocated_numbers(next_guest) == ['M008']
