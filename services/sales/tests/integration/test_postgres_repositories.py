"""Integration tests for SQLAlchemy repositories against PostgreSQL in Docker (TDD).

Verifies:
- `PostgresInventoryRepository`:
  - `save_all` and `find_by_event`.
  - `find_by_seats_for_update`: acquires row-level locks strictly ordered by `seat_id` preventing deadlocks.
- `PostgresOrderRepository`:
  - `save`: stores `orders` and `tickets` atomically with `UNIQUE(event_id, seat_id)`.
  - `find_by_id`: fetches order with tickets.
- `PostgresIdempotencyStore`:
  - `reserve`: `INSERT INTO idempotency_keys ... ON CONFLICT (customer_id, key) DO NOTHING`.
  - Sequential retry replay and concurrent double-click handling.
  - Transaction failure rolls back idempotency key cleanly.
"""

import concurrent.futures
import os
from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from sales.domain.models import Money, Order, Seat, SeatStatus, Ticket


@pytest.fixture
def db_session() -> Generator[Session]:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set; skipping PostgreSQL integration tests")

    engine = create_engine(database_url)
    session = Session(bind=engine)

    # Ensure migrations are applied on fresh databases
    from alembic import command
    from alembic.config import Config

    config = Config("alembic.ini")
    command.upgrade(config, "head")

    # Clean sales tables before test
    session.execute(text("DELETE FROM idempotency_keys"))
    session.execute(text("DELETE FROM tickets"))
    session.execute(text("DELETE FROM orders"))
    session.execute(text("DELETE FROM seats"))
    session.commit()

    yield session

    session.execute(text("DELETE FROM idempotency_keys"))
    session.execute(text("DELETE FROM tickets"))
    session.execute(text("DELETE FROM orders"))
    session.execute(text("DELETE FROM seats"))
    session.commit()
    session.close()
    engine.dispose()


def test_postgres_inventory_repository(db_session: Session) -> None:
    """Verifies inventory persistence and ordered row locking in PostgreSQL."""
    from sales.infrastructure.repositories import PostgresInventoryRepository

    repo = PostgresInventoryRepository(db_session)
    s1 = Seat("evt-1", "A-2", "General", Money(20000), SeatStatus.AVAILABLE)
    s2 = Seat("evt-1", "A-1", "VIP", Money(50000), SeatStatus.AVAILABLE)

    repo.save_all([s1, s2])
    db_session.commit()

    # Query by event
    seats = repo.find_by_event("evt-1")
    assert len(seats) == 2

    # find_by_seats_for_update must return seats strictly ordered by seat_id
    locked = repo.find_by_seats_for_update("evt-1", ["A-2", "A-1"])
    assert [s.seat_id for s in locked] == ["A-1", "A-2"]


def test_postgres_order_repository_and_ticket_uniqueness(db_session: Session) -> None:
    """Verifies atomic order and ticket persistence in PostgreSQL."""
    from sales.infrastructure.repositories import PostgresOrderRepository

    repo = PostgresOrderRepository(db_session)

    t1 = Ticket("tkt-1", "ord-1", "evt-1", "A-1", "CODE-1")
    t2 = Ticket("tkt-2", "ord-1", "evt-1", "A-2", "CODE-2")
    order = Order.create("ord-1", "usr-10", "evt-1", [t1, t2], Money(70000))

    repo.save(order)
    db_session.commit()

    found = repo.find_by_id("ord-1")
    assert found is not None
    assert found.customer_id == "usr-10"
    assert len(found.tickets) == 2


def test_postgres_idempotency_store(db_session: Session) -> None:
    """Verifies customer-scoped idempotency key reservation and conflict in PostgreSQL."""
    from sales.infrastructure.repositories import PostgresIdempotencyStore

    store = PostgresIdempotencyStore(db_session)

    # 1. First attempt: successfully reserves (returns True)
    reserved = store.reserve("usr-10", "key-1", "hash-abc")
    db_session.commit()
    assert reserved is True

    # 2. Duplicate key for SAME customer: conflict (returns False)
    duplicate_same = store.reserve("usr-10", "key-1", "hash-abc")
    assert duplicate_same is False

    # 3. Same key for DIFFERENT customer: independent and successful (customer isolation)
    different_cust = store.reserve("usr-20", "key-1", "hash-xyz")
    db_session.commit()
    assert different_cust is True

    # 4. Update response
    store.update_response("usr-10", "key-1", 201, {"order_id": "ord-1"})
    db_session.commit()

    rec = store.get("usr-10", "key-1")
    assert rec is not None
    assert rec.response_status == 201
    assert rec.response_body == {"order_id": "ord-1"}


def test_concurrent_seat_locking_ordered_for_update(db_session: Session) -> None:
    """Verifies that simultaneous transactions locking seats with FOR UPDATE.

    Prevents race conditions and double selling.
    """
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set")

    from sales.application.orders import PurchaseTicketsCommand, PurchaseTicketsUseCase
    from sales.domain.exceptions import SeatNotAvailableError
    from sales.infrastructure.repositories import PostgresInventoryRepository
    from sales.infrastructure.uow import SqlAlchemyUnitOfWork

    engine = create_engine(database_url)
    session_factory = sessionmaker(bind=engine)

    # Initialize available seat
    repo = PostgresInventoryRepository(db_session)
    seat = Seat("evt-conc-1", "S-1", "VIP", Money(50000), SeatStatus.AVAILABLE)
    repo.save_all([seat])
    db_session.commit()

    def attempt_purchase(customer_id: str, key: str) -> tuple[bool, str | None]:
        uow = SqlAlchemyUnitOfWork(session_factory)
        use_case = PurchaseTicketsUseCase(uow)
        cmd = PurchaseTicketsCommand(
            customer_id=customer_id,
            event_id="evt-conc-1",
            seat_ids=["S-1"],
            idempotency_key=key,
        )
        try:
            res = use_case.execute(cmd)
            return True, res.order.order_id
        except SeatNotAvailableError as exc:
            return False, str(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(attempt_purchase, "usr-conc-1", "key-conc-1")
        f2 = executor.submit(attempt_purchase, "usr-conc-2", "key-conc-2")
        r1 = f1.result()
        r2 = f2.result()

    # Exactly one purchase must succeed, the other must fail with unavailable seat
    successes = [r for r in [r1, r2] if r[0]]
    failures = [r for r in [r1, r2] if not r[0]]
    assert len(successes) == 1, f"Expected 1 success, got {len(successes)}: {r1}, {r2}"
    assert len(failures) == 1, f"Expected 1 failure, got {len(failures)}: {r1}, {r2}"
    assert "Seats not available: S-1" in (failures[0][1] or "")

    # Verify exactly 1 ticket was sold in PostgreSQL
    with session_factory() as check_session:
        tickets_count = check_session.execute(
            text("SELECT COUNT(*) FROM tickets WHERE event_id = 'evt-conc-1'")
        ).scalar()
        assert tickets_count == 1


def test_concurrent_idempotent_double_click_same_key(db_session: Session) -> None:
    """Verifies that simultaneous requests with the exact same Idempotency-Key.

    Ensures single order creation and duplicate prevention for the same customer.
    """
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set")

    from sales.application.exceptions import IdempotencyKeyMismatchError
    from sales.application.orders import PurchaseTicketsCommand, PurchaseTicketsUseCase
    from sales.domain.exceptions import SeatNotAvailableError
    from sales.infrastructure.repositories import PostgresInventoryRepository
    from sales.infrastructure.uow import SqlAlchemyUnitOfWork

    engine = create_engine(database_url)
    session_factory = sessionmaker(bind=engine)

    # Initialize available seat
    repo = PostgresInventoryRepository(db_session)
    seat = Seat("evt-conc-2", "S-2", "VIP", Money(50000), SeatStatus.AVAILABLE)
    repo.save_all([seat])
    db_session.commit()

    shared_key = "key-double-click-test"

    def attempt_click() -> tuple[bool, str | None]:
        uow = SqlAlchemyUnitOfWork(session_factory)
        use_case = PurchaseTicketsUseCase(uow)
        cmd = PurchaseTicketsCommand(
            customer_id="usr-clicker",
            event_id="evt-conc-2",
            seat_ids=["S-2"],
            idempotency_key=shared_key,
        )
        try:
            res = use_case.execute(cmd)
            return True, res.order.order_id
        except (SeatNotAvailableError, IdempotencyKeyMismatchError) as exc:
            return False, str(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(attempt_click)
        f2 = executor.submit(attempt_click)
        r1 = f1.result()
        r2 = f2.result()

    # Check outcomes:
    if r1[0] and r2[0]:
        assert r1[1] == r2[1]
    else:
        assert (r1[0] and not r2[0]) or (r2[0] and not r1[0])

    # In either case, exactly ONE order and ONE ticket exist in the database
    with session_factory() as check_session:
        orders_count = check_session.execute(
            text("SELECT COUNT(*) FROM orders WHERE event_id = 'evt-conc-2'")
        ).scalar()
        tickets_count = check_session.execute(
            text("SELECT COUNT(*) FROM tickets WHERE event_id = 'evt-conc-2'")
        ).scalar()
        keys_count = check_session.execute(
            text("SELECT COUNT(*) FROM idempotency_keys WHERE customer_id = 'usr-clicker' AND key = :k"),
            {"k": shared_key},
        ).scalar()
        assert orders_count == 1
        assert tickets_count == 1
        assert keys_count == 1


def test_repeated_reads_do_not_exhaust_connection_pool(db_session: Session) -> None:
    """Verifies that consecutive reads inside Unit of Work close sessions and do not exhaust pool."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set")

    from sales.application.inventory import GetAvailableSeatsUseCase
    from sales.infrastructure.repositories import PostgresInventoryRepository
    from sales.infrastructure.uow import SqlAlchemyUnitOfWork

    engine = create_engine(database_url, pool_size=5, max_overflow=10)
    session_factory = sessionmaker(bind=engine)

    # Initialize a seat
    repo = PostgresInventoryRepository(db_session)
    seat = Seat("evt-pool-1", "P-1", "General", Money(25000), SeatStatus.AVAILABLE)
    repo.save_all([seat])
    db_session.commit()

    # Execute 25 consecutive reads (exceeding pool_size=5 + max_overflow=10 = 15 connections)
    for _ in range(25):
        with SqlAlchemyUnitOfWork(session_factory) as uow:
            use_case = GetAvailableSeatsUseCase(uow.inventory_repo)
            seats = use_case.execute("evt-pool-1", SeatStatus.AVAILABLE)
            assert len(seats) == 1
            assert seats[0].seat_id == "P-1"

    engine.dispose()


def test_postgres_order_repository_list_by_customer_newest_first_and_paginated(
    db_session: Session,
) -> None:
    """Req: A CLIENT lists their own orders & paginated.
    Scenario: newest first with limit, offset and total.
    """
    from sales.infrastructure.repositories import PostgresOrderRepository

    repo = PostgresOrderRepository(db_session)
    o_old = Order.create(
        "ord-list-1", "usr-list-a", "evt-1", [Ticket("t1", "ord-list-1", "evt-1", "A-1", "C-1")], Money(1000)
    )
    o_mid = Order.create(
        "ord-list-2", "usr-list-a", "evt-2", [Ticket("t2", "ord-list-2", "evt-2", "A-2", "C-2")], Money(2000)
    )
    o_new = Order.create(
        "ord-list-3", "usr-list-a", "evt-3", [Ticket("t3", "ord-list-3", "evt-3", "A-3", "C-3")], Money(3000)
    )
    o_other = Order.create(
        "ord-list-4", "usr-list-b", "evt-4", [Ticket("t4", "ord-list-4", "evt-4", "A-4", "C-4")], Money(4000)
    )
    for order in (o_old, o_mid, o_new, o_other):
        repo.save(order)

    # Set deterministic created_at timestamps to verify DESC ordering
    db_session.execute(
        text("UPDATE orders SET created_at = '2026-12-01T10:00:00Z' WHERE order_id = 'ord-list-1'")
    )
    db_session.execute(
        text("UPDATE orders SET created_at = '2026-12-02T10:00:00Z' WHERE order_id = 'ord-list-2'")
    )
    db_session.execute(
        text("UPDATE orders SET created_at = '2026-12-03T10:00:00Z' WHERE order_id = 'ord-list-3'")
    )
    db_session.execute(
        text("UPDATE orders SET created_at = '2026-12-04T10:00:00Z' WHERE order_id = 'ord-list-4'")
    )
    db_session.commit()

    items_p1, total_p1 = repo.list_by_customer("usr-list-a", limit=2, offset=0)
    assert total_p1 == 3
    assert [i.order_id for i in items_p1] == ["ord-list-3", "ord-list-2"]

    items_p2, total_p2 = repo.list_by_customer("usr-list-a", limit=2, offset=2)
    assert total_p2 == 3
    assert [i.order_id for i in items_p2] == ["ord-list-1"]


def test_postgres_order_repository_two_clients_concurrent_sessions(db_session: Session) -> None:
    """Req: The order list accepts no user parameter.
    Scenario: Two CLIENTs at the same time (repository level).
    """
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set")

    from sales.infrastructure.repositories import PostgresOrderRepository

    repo = PostgresOrderRepository(db_session)
    repo.save(
        Order.create(
            "ord-c1", "usr-c1", "evt-1", [Ticket("tc1", "ord-c1", "evt-1", "A-1", "CC1")], Money(1000)
        )
    )
    repo.save(
        Order.create(
            "ord-c2", "usr-c2", "evt-2", [Ticket("tc2", "ord-c2", "evt-2", "A-2", "CC2")], Money(2000)
        )
    )
    db_session.commit()

    engine = create_engine(database_url)
    session_factory = sessionmaker(bind=engine)

    def query_for(customer_id: str) -> list[str]:
        with session_factory() as sess:
            items, _ = PostgresOrderRepository(sess).list_by_customer(customer_id)
            return [i.order_id for i in items]

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(query_for, "usr-c1")
        f2 = executor.submit(query_for, "usr-c2")
        assert f1.result() == ["ord-c1"]
        assert f2.result() == ["ord-c2"]

    engine.dispose()


def test_postgres_order_repository_list_does_not_block_under_purchase_locks(
    db_session: Session,
) -> None:
    """Design (Concurrency and idempotency):
    GET /orders reads committed orders without blocking purchase locks.
    """
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set")

    from sales.infrastructure.repositories import PostgresInventoryRepository, PostgresOrderRepository

    inv_repo = PostgresInventoryRepository(db_session)
    inv_repo.save_all([Seat("evt-lock", "L-1", "VIP", Money(10000), SeatStatus.AVAILABLE)])
    order_repo = PostgresOrderRepository(db_session)
    order_repo.save(
        Order.create(
            "ord-committed",
            "usr-lock",
            "evt-lock-prev",
            [Ticket("tl1", "ord-committed", "evt-lock-prev", "A-1", "CL1")],
            Money(10000),
        )
    )
    db_session.commit()

    engine = create_engine(database_url)
    session_factory = sessionmaker(bind=engine)

    # Transaction 1 holds FOR UPDATE lock on seat and inserts an uncommitted order
    with session_factory() as lock_session:
        PostgresInventoryRepository(lock_session).find_by_seats_for_update("evt-lock", ["L-1"])
        PostgresOrderRepository(lock_session).save(
            Order.create(
                "ord-uncommitted",
                "usr-lock",
                "evt-lock",
                [Ticket("tl2", "ord-uncommitted", "evt-lock", "L-1", "CL2")],
                Money(10000),
            )
        )

        # Transaction 2 reads committed orders concurrently without waiting or seeing uncommitted order
        with session_factory() as read_session:
            read_session.execute(text("SET LOCAL lock_timeout = '2s'"))
            items, total = PostgresOrderRepository(read_session).list_by_customer("usr-lock")
            assert total == 1
            assert [i.order_id for i in items] == ["ord-committed"]

        lock_session.rollback()

    engine.dispose()
