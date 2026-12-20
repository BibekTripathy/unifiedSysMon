"""Charts feature: extra system metrics in GET /api/metrics (additive fields)."""
from collections import namedtuple

import psutil
import pytest

sswap = namedtuple("sswap", "total used free percent sin sout")
sdiskio = namedtuple(
    "sdiskio", "read_count write_count read_bytes write_bytes read_time write_time"
)
shwtemp = namedtuple("shwtemp", "label current high critical")


def get_data(client):
    r = client.get("/api/metrics")
    assert r.status_code == 200
    return r.json()["data"]


def fake_temps(groups):
    """Build a sensors_temperatures replacement from {group: [current, ...]}."""
    def fake(*args, **kwargs):
        return {
            name: [shwtemp("s%d" % i, c, None, None) for i, c in enumerate(vals)]
            for name, vals in groups.items()
        }
    return fake


def raiser(exc):
    def fake(*args, **kwargs):
        raise exc
    return fake


# --- shape on a normal run -------------------------------------------------

def test_new_fields_are_present(logged_in_client):
    data = get_data(logged_in_client)
    assert {"swap", "disk_io", "load_avg", "temperatures", "host"} <= set(data)


def test_existing_fields_are_still_present(logged_in_client):
    data = get_data(logged_in_client)
    assert {"cpu", "memory", "disk", "network", "uptime", "sampled_at"} <= set(data)


def test_host_fields_have_the_right_types(logged_in_client):
    host = get_data(logged_in_client)["host"]
    assert isinstance(host["hostname"], str)
    assert isinstance(host["os"], str)
    assert isinstance(host["arch"], str)
    assert host["cpu_count"] is None or isinstance(host["cpu_count"], int)
    assert host["cpu_model"] is None or isinstance(host["cpu_model"], str)


def test_temperatures_is_an_object_of_numbers(logged_in_client):
    temps = get_data(logged_in_client)["temperatures"]
    assert isinstance(temps, dict)
    for name, value in temps.items():
        assert isinstance(name, str)
        assert isinstance(value, (int, float))


# --- swap ------------------------------------------------------------------

def test_swap_comes_from_psutil(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "swap_memory", lambda: sswap(1000, 250, 750, 25.0, 0, 0)
    )
    swap = get_data(logged_in_client)["swap"]
    assert swap == {"total": 1000, "used": 250, "percent": 25.0}


# --- disk io ---------------------------------------------------------------

def test_disk_io_comes_from_psutil(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "disk_io_counters", lambda *a, **k: sdiskio(1, 2, 4096, 8192, 0, 0)
    )
    assert get_data(logged_in_client)["disk_io"] == {
        "read_bytes": 4096,
        "write_bytes": 8192,
    }


def test_disk_io_is_null_when_psutil_returns_none(logged_in_client, monkeypatch):
    monkeypatch.setattr(psutil, "disk_io_counters", lambda *a, **k: None)
    assert get_data(logged_in_client)["disk_io"] is None


def test_disk_io_is_null_when_psutil_raises(logged_in_client, monkeypatch):
    monkeypatch.setattr(psutil, "disk_io_counters", raiser(RuntimeError("boom")))
    data = get_data(logged_in_client)
    assert data["disk_io"] is None
    assert "cpu" in data


# --- load average ----------------------------------------------------------

def test_load_avg_is_three_floats(logged_in_client, monkeypatch):
    monkeypatch.setattr(psutil, "getloadavg", lambda: (0.5, 1.25, 2.0))
    load = get_data(logged_in_client)["load_avg"]
    assert load == [0.5, 1.25, 2.0]
    assert all(isinstance(x, float) for x in load)


def test_load_avg_is_null_on_oserror(logged_in_client, monkeypatch):
    monkeypatch.setattr(psutil, "getloadavg", raiser(OSError("no loadavg")))
    assert get_data(logged_in_client)["load_avg"] is None


def test_load_avg_is_null_when_psutil_has_no_getloadavg(logged_in_client, monkeypatch):
    monkeypatch.delattr(psutil, "getloadavg", raising=False)
    assert get_data(logged_in_client)["load_avg"] is None


# --- temperatures ----------------------------------------------------------

def test_temperature_is_the_max_per_group(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "sensors_temperatures",
        fake_temps({"coretemp": [40.0, 62.0, 55.0], "nvme": [33.0]}),
        raising=False,
    )
    assert get_data(logged_in_client)["temperatures"] == {"coretemp": 62.0, "nvme": 33.0}


def test_out_of_range_readings_are_ignored(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "sensors_temperatures",
        fake_temps({"cpu": [0, -5, 150, 200, None, 48.0]}),
        raising=False,
    )
    assert get_data(logged_in_client)["temperatures"] == {"cpu": 48.0}


def test_group_without_a_valid_reading_is_omitted(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "sensors_temperatures",
        fake_temps({"bad": [0, -1, 150, None], "empty": [], "good": [51.0]}),
        raising=False,
    )
    assert get_data(logged_in_client)["temperatures"] == {"good": 51.0}


def test_temperature_is_rounded_to_one_decimal(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "sensors_temperatures",
        fake_temps({"cpu": [45.26]}),
        raising=False,
    )
    assert get_data(logged_in_client)["temperatures"] == {"cpu": 45.3}


def test_temperatures_empty_when_psutil_lacks_sensors(logged_in_client, monkeypatch):
    monkeypatch.delattr(psutil, "sensors_temperatures", raising=False)
    assert get_data(logged_in_client)["temperatures"] == {}


def test_temperatures_empty_when_psutil_raises(logged_in_client, monkeypatch):
    monkeypatch.setattr(
        psutil, "sensors_temperatures", raiser(RuntimeError("boom")), raising=False
    )
    assert get_data(logged_in_client)["temperatures"] == {}


# --- one failing collector does not break the endpoint ----------------------

def test_failing_swap_collector_does_not_break_the_endpoint(logged_in_client, monkeypatch):
    monkeypatch.setattr(psutil, "swap_memory", raiser(RuntimeError("boom")))
    data = get_data(logged_in_client)
    for key in ("cpu", "memory", "disk", "network", "uptime", "sampled_at",
                "disk_io", "load_avg", "temperatures", "host"):
        assert key in data


@pytest.mark.parametrize("name", ["disk_io_counters", "getloadavg"])
def test_other_failing_collectors_keep_the_endpoint_alive(logged_in_client, monkeypatch, name):
    monkeypatch.setattr(psutil, name, raiser(RuntimeError("boom")))
    data = get_data(logged_in_client)
    assert "swap" in data and "host" in data and "memory" in data
