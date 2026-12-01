from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from test_registration import wechat, register, login, headers, FakeWechat


def test_member_numbers_are_sequential_stable_and_queryable(client, db, wechat, finance_headers, member_headers):
    first = register(client).json()
    second = register(client, 'bob', 'phone-two').json()
    assert first['member_no'] == '10000002'  # Existing development member is first.
    assert second['member_no'] == '10000003'
    assert login(client)['member_no'] == first['member_no']
    assert client.get('/api/v1/members/me', headers=headers(first)).json()['member_no'] == first['member_no']
    path = f"/api/v1/operations/wallet-by-member-no?member_no={first['member_no']}"
    result = client.get(path, headers=finance_headers)
    assert result.status_code == 200, result.text
    assert result.json()['member_id'] == first['member_id']
    assert result.json()['member_no'] == first['member_no']
    assert client.get(path, headers=member_headers).status_code == 403
    assert client.get('/api/v1/operations/wallet-by-member-no?member_no=99999999', headers=finance_headers).status_code == 404


def test_number_allocation_is_concurrent_and_deleted_numbers_are_not_reused(client, db):
    from app.core.database import SessionLocal
    from app.modules.identity.models import Member
    def create(index):
        with SessionLocal() as session:
            member = Member(id=f'number-test-{index}')
            session.add(member); session.commit()
            return member.member_no
    with ThreadPoolExecutor(max_workers=4) as pool:
        numbers = list(pool.map(create, range(12)))
    assert sorted(numbers) == list(range(10000002, 10000014))
    with SessionLocal() as session:
        row = session.get(Member, 'number-test-11')
        session.delete(row); session.commit()
    assert create(12) == 10000014


def test_cross_app_phone_consent_links_one_member_number_and_wallet(client, db, wechat):
    from app.modules.identity.wechat import get_wechat_client
    from app.modules.identity.models import Member, Identity
    from app.modules.wallet.models import MemberAccount
    from sqlalchemy import func
    first = register(client, nickname='原昵称').json()
    db.get(MemberAccount, first['member_id']).principal_cents = 8300; db.commit()
    class DiningWechat(FakeWechat):
        appid = 'test-dining-app'
    client.app.dependency_overrides[get_wechat_client] = lambda: DiningWechat()
    challenge = login(client, 'dining-alice')
    body = {'registration_token': challenge['registration_token'], 'phone_code': 'phone-one',
            'nickname': '新昵称', 'consent': True, 'link_existing': True}
    linked = client.post('/api/v1/auth/wechat/register', json=body)
    assert linked.status_code == 200, linked.text
    assert linked.json()['member_no'] == first['member_no']
    assert linked.json()['member_id'] == first['member_id']
    assert linked.json()['nickname'] == '原昵称'
    assert client.get('/api/v1/wallet/balance', headers=headers(linked.json())).json()['available_cents'] == 8300
    assert db.scalar(select(func.count(Member.id))) == 2
    assert db.scalar(select(func.count(Identity.id)).where(Identity.member_id == first['member_id'])) == 2
    assert login(client, 'dining-alice')['member_no'] == first['member_no']


def test_same_app_different_identity_cannot_take_existing_account(client, wechat):
    register(client)
    challenge = login(client, 'bob')
    result = client.post('/api/v1/auth/wechat/register', json={
        'registration_token': challenge['registration_token'], 'phone_code': 'phone-one',
        'consent': True, 'link_existing': True})
    assert result.status_code == 409


def test_member_number_cannot_be_changed_after_creation(client, db):
    import pytest
    from app.modules.identity.models import Member
    member = db.get(Member, 'member-demo')
    with pytest.raises(ValueError, match='会员号'):
        member.member_no = 99999999
        db.flush()


def test_wechat_clients_use_independent_app_configurations(client):
    from app.core.config import get_settings
    from app.modules.identity.wechat import get_wechat_client
    from app.core.errors import ApiError
    from pydantic import SecretStr
    import pytest
    settings = get_settings()
    settings.wechat_ticket_appid = 'ticket-config'; settings.wechat_ticket_appsecret = SecretStr('ticket-secret')
    settings.wechat_dining_appid = 'dining-config'; settings.wechat_dining_appsecret = SecretStr('dining-secret')
    assert get_wechat_client('ticket').appid == 'ticket-config'
    assert get_wechat_client('dining').appid == 'dining-config'
    settings.wechat_dining_appsecret = None
    with pytest.raises(ApiError): get_wechat_client('dining')
