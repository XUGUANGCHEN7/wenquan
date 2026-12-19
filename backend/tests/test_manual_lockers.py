from test_batch_ticket_verification import make_order


def test_manual_lockers_expand_assign_with_ticket_and_finish(client, db, member_headers, frontdesk_headers):
    created = client.post('/api/v1/operations/lockers/expand', headers=frontdesk_headers, json={'zone':'FEMALE','count':2})
    assert created.status_code == 201, created.text
    lockers = created.json()['lockers']
    assert len(lockers) == 2 and lockers[0]['zone'] == 'FEMALE'
    # Use a real paid ticket and the batch admission operation.
    order, numbers = make_order(client, member_headers, 2)
    tickets = [{"ticket_no": number} for number in numbers]
    payload={'order_no':order, 'ticket_nos':[tickets[0]['ticket_no']], 'request_id':'manual-locker-test',
             'locker_assignments':{tickets[0]['ticket_no']:lockers[0]['id']}}
    response=client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()['locker_allocations'] == {
        tickets[0]['ticket_no']: {key: lockers[0][key] for key in ('id', 'number', 'zone')}
    }
    overview=client.get('/api/v1/operations/access/overview',headers=frontdesk_headers).json()
    row=next(x for x in overview['lockers'] if x['id']==lockers[0]['id'])
    assert row['status']=='IN_USE' and row['ticket_no']==tickets[0]['ticket_no']
    conflict=client.post('/api/v1/operations/tickets/admit-batch', headers=frontdesk_headers,json={
        **payload,'request_id':'manual-locker-conflict','ticket_nos':[tickets[1]['ticket_no']],
        'locker_assignments':{tickets[1]['ticket_no']:lockers[0]['id']}})
    assert conflict.status_code == 409
    details=client.get(f"/api/v1/tickets/orders/{order}",headers=member_headers).json()
    assert details["tickets"][1]["status"]=="UNUSED"
    end=client.post(f"/api/v1/operations/lockers/{lockers[0]['id']}/finish",headers=frontdesk_headers,json={'reason':'人工确认结束','manual_use_id':row['manual_use_id']})
    assert end.status_code==200
    assert client.get('/api/v1/operations/access/overview',headers=frontdesk_headers).json()['device_tasks']==overview['device_tasks']

    rows=client.get('/api/v1/operations/access/overview',headers=frontdesk_headers).json()['lockers']
    assert next(x for x in rows if x['id']==lockers[0]['id'])['status']=='FREE'
    replay=client.post('/api/v1/operations/tickets/admit-batch',headers=frontdesk_headers,json=payload)
    assert replay.status_code==200
    assert replay.json() == response.json()
    changed=client.post('/api/v1/operations/tickets/admit-batch',headers=frontdesk_headers,json={**payload,'locker_assignments':{tickets[0]['ticket_no']:lockers[1]['id']}})
    assert changed.status_code==409

    second=client.post('/api/v1/operations/tickets/admit-batch',headers=frontdesk_headers,json={
        **payload,'request_id':'new-locker-guest','ticket_nos':[tickets[1]['ticket_no']],
        'locker_assignments':{tickets[1]['ticket_no']:lockers[0]['id']}})
    assert second.status_code==200
    stale=client.post(f"/api/v1/operations/lockers/{lockers[0]['id']}/finish",headers=frontdesk_headers,
        json={'reason':'旧页面重试','manual_use_id':row['manual_use_id']})
    assert stale.status_code==409
    assert client.put(f"/api/v1/operations/lockers/{lockers[0]['id']}/zone",headers=frontdesk_headers,json={'zone':'MALE'}).status_code==409
    assert client.put(f"/api/v1/operations/lockers/{lockers[1]['id']}/zone",headers=frontdesk_headers,json={'zone':'MALE'}).status_code==200
    assert client.post('/api/v1/operations/lockers/expand',headers=member_headers,json={'zone':'MALE','count':1}).status_code==403

    history = client.get(f"/api/v1/operations/lockers/{lockers[0]['id']}/uses", headers=frontdesk_headers)
    assert history.status_code == 200, history.text
    uses = history.json()["uses"]
    assert len(uses) == 2
    assert uses[0]["ticket_no"] == tickets[1]["ticket_no"] and uses[0]["status"] == "ACTIVE"
    assert uses[1]["ticket_no"] == tickets[0]["ticket_no"] and uses[1]["status"] == "ENDED"
    assert uses[1]["order_no"] == order
    assert uses[1]["started_at"] and uses[1]["ended_at"]
    assert client.get(f"/api/v1/operations/lockers/{lockers[0]['id']}/uses", headers=member_headers).status_code == 403
