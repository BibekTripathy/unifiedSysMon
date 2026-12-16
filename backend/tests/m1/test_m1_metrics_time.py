"""M1 item 14: /api/metrics reports when the server took the sample."""
import time


def test_sampled_at_is_the_server_time_of_the_request(logged_in_client):
    before = time.time()
    r = logged_in_client.get("/api/metrics")
    after = time.time()
    assert r.status_code == 200
    data = r.json()["data"]
    assert isinstance(data["sampled_at"], float)
    assert before <= data["sampled_at"] <= after


def test_existing_metric_fields_are_unchanged(logged_in_client):
    data = logged_in_client.get("/api/metrics").json()["data"]
    assert {"cpu", "memory", "disk", "network", "uptime", "sampled_at"} <= set(data)
    assert {"bytes_sent", "bytes_recv"} <= set(data["network"])
