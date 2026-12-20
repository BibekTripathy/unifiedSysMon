"""M1 item 10: two concurrent first registrations create exactly one account."""
import threading

import main
from conftest import SETUP_CODE


def test_concurrent_first_registrations_create_one_account(make_client, db_session, monkeypatch):
    original_count_users = main.count_users
    barrier = threading.Barrier(2)

    def waiting_count_users(db):
        try:
            barrier.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return original_count_users(db)

    monkeypatch.setattr(main, "count_users", waiting_count_users)

    clients = [make_client(), make_client()]
    statuses = [None, None]
    errors = []

    def register(i, username):
        try:
            r = clients[i].post("/api/register",
                                data={"username": username, "password": "correct-horse-1",
                                        "setup_code": SETUP_CODE})
            statuses[i] = r.status_code
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)

    threads = [threading.Thread(target=register, args=(i, name))
               for i, name in enumerate(["alice", "bob"])]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert not errors, errors
    assert sorted(statuses) == [200, 401]
    db_session.expire_all()
    assert original_count_users(db_session) == 1
