import pytest
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import Session


@pytest.fixture
def foreign_key_session(tmp_path):
    from app.models import Base
    from app.modules.seed import seed_development_data

    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'seed.sqlite3'}")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            seed_development_data(session)
            yield session
    finally:
        engine.dispose()


def test_seed_with_foreign_keys_enabled_is_repeatable(foreign_key_session):
    from app.models import Base
    from app.modules.seed import seed_development_data

    session = foreign_key_session
    before = {table.name: session.scalar(select(func.count()).select_from(table))
              for table in Base.metadata.sorted_tables}
    assert before["merchants"] == 1
    assert before["menu_items"] == 3
    assert before["private_bookings"] == before["room_uses"] == 1
    seed_development_data(session)
    after = {table.name: session.scalar(select(func.count()).select_from(table))
             for table in Base.metadata.sorted_tables}
    assert after == before
    assert session.execute(text("PRAGMA foreign_key_check")).all() == []


@pytest.mark.parametrize("scene", ["PRIVATE_ROOM", "PUBLIC_RESTAURANT"])
def test_dining_payment_with_foreign_keys(foreign_key_session, scene):
    from app.modules.dining.service import DiningService
    from app.modules.payments.service import PaymentService

    session = foreign_key_session
    food, order = DiningService.create_order(
        session, member_id=None, room_code="ROOM-01" if scene == "PRIVATE_ROOM" else None,
        dining_scene=scene, items=[("menu-noodles", 1)])
    payment = PaymentService.create_payment(session, order.order_no, None, "WECHAT")
    PaymentService.confirm_mock(session, payment.payment_no, member_id=None, mock_enabled=True)
    session.commit()
    assert order.status == "PAID" and food.fulfillment_status == "QUEUED"


@pytest.mark.parametrize("issued", [False, True])
def test_deposit_payment_and_refund_with_foreign_keys(foreign_key_session, issued):
    from datetime import date
    from app.modules.access.service import AccessService
    from app.modules.payments.service import PaymentService
    from app.modules.tickets.models import Ticket
    from app.modules.tickets.service import TicketService
    from app.modules.wallet.service import WalletService

    session = foreign_key_session
    WalletService.credit(session, "member-demo", 10000, 0, "fk-credit")
    batch, ticket_order = TicketService.create_order(
        session, member_id="member-demo", visit_date=date.today(), adult_count=1, child_count=0)
    PaymentService.create_payment(session, ticket_order.order_no, "member-demo", "BALANCE")
    ticket = session.scalar(select(Ticket).where(Ticket.batch_id == batch.id))
    group, order = AccessService.create_deposit_order(
        session, payer_member_id="member-demo", ticket_nos=[ticket.ticket_no])
    payment = PaymentService.create_payment(session, order.order_no, "member-demo", "WECHAT")
    PaymentService.confirm_mock(session, payment.payment_no, member_id="member-demo", mock_enabled=True)
    session.commit()
    assert order.status == "PAID" and group.deposits[0].status == "PAID"
    deposit = group.deposits[0]
    if issued:
        from app.modules.devices.service import DeviceService

        binding, task = AccessService.issue_card(
            session, deposit.id, card_id="card-01", operator="test", request_id="fk-issue")
        DeviceService.claim(session, task.id, worker_id="fk-worker", reader_id="fk-reader")
        DeviceService.start(session, task.id, worker_id="fk-worker")
        DeviceService.report(session, task.id, worker_id="fk-worker", result="SUCCEEDED")
        _, refund, _ = AccessService.return_card(
            session, binding.id, operator="test", reason="FK regression", request_id="fk-return")
    else:
        refund = AccessService.refund_unissued_deposit(session, deposit.id, reason="FK regression")
    session.commit()
    assert deposit.refund_id == refund.id
    assert deposit.status == "REFUND_PENDING"
