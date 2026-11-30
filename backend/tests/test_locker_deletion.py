from sqlalchemy import select


def test_delete_free_locker_hides_it_and_preserves_number_history(client, db, frontdesk_headers, member_headers):
    created=client.post('/api/v1/operations/lockers/expand',headers=frontdesk_headers,json={'zone':'MALE','count':1}).json()['lockers'][0]
    path=f"/api/v1/operations/lockers/{created['id']}"
    response=client.delete(path,headers=frontdesk_headers)
    assert response.status_code==200,response.text
    assert client.delete(path,headers=frontdesk_headers).status_code==200
    from app.modules.access.models import Locker
    assert db.get(Locker,created['id']).active is False
    rows=client.get('/api/v1/operations/access/overview',headers=frontdesk_headers).json()['lockers']
    assert created['id'] not in {row['id'] for row in rows}
    next_locker=client.post('/api/v1/operations/lockers/expand',headers=frontdesk_headers,json={'zone':'MALE','count':1}).json()['lockers'][0]
    assert next_locker['number'] != created['number']
    from test_batch_ticket_verification import make_order
    order,tickets=make_order(client,member_headers,1)
    rejected=client.post('/api/v1/operations/tickets/admit-batch',headers=frontdesk_headers,json={
        'order_no':order,'ticket_nos':tickets,'request_id':'deleted-locker-assignment','locker_assignments':{tickets[0]:created['id']}})
    assert rejected.status_code==409


def test_in_use_locker_cannot_be_deleted(client, db, frontdesk_headers, member_headers):
    from app.modules.access.models import Locker
    locker=db.get(Locker,'locker-001');locker.status='IN_USE';db.commit()
    path='/api/v1/operations/lockers/locker-001'
    assert client.delete(path,headers=member_headers).status_code==403
    assert client.delete(path,headers=frontdesk_headers).status_code==409


def test_unassigned_locker_migration_moves_all_to_female(client, db):
    import os,subprocess,sys
    from pathlib import Path
    from app.modules.access.models import Locker
    lockers=db.scalars(select(Locker)).all()
    original={row.id:row.number for row in lockers}
    for locker in lockers:locker.zone='UNASSIGNED'
    db.commit()
    env={**os.environ,'DATABASE_URL':db.bind.url.render_as_string(hide_password=False)}
    for command,target in [('stamp','e7f8a9b0c1d2'),('upgrade','head')]:
        run=subprocess.run([sys.executable,'-m','alembic',command,target],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True)
        assert run.returncode==0,run.stderr
    db.expire_all()
    assert all(row.zone=='FEMALE' and row.number==original[row.id] for row in db.scalars(select(Locker)).all())
