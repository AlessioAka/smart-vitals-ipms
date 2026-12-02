"""T21 · Week 7 latency percentiles (/metrics), Week 11 model confidence and the subgroup view."""
from app.main import percentile
from tests.helpers import auth, make_client, normal_reading, post


def test_percentile_nearest_rank():
    values = list(range(1, 101))   # 1..100
    assert (percentile(values, 50), percentile(values, 95), percentile(values, 99)) == (50, 95, 99)
    assert percentile([], 95) is None and percentile([7], 99) == 7


def test_metrics_reports_the_slow_tail():
    c = make_client()
    for m in range(5):
        post(c, normal_reading(minute=m))
    m = c.get("/metrics", headers=auth(c)).get_json()
    assert m["readings_measured"] == 5 and m["p50_ms"] <= m["p95_ms"] <= m["p99_ms"]
    assert m["outcomes"] == {"created": 5} and m["readings_last_minute"] == 5


def test_metrics_needs_a_login():
    assert make_client().get("/metrics").status_code == 401


def test_confidence_is_stored_with_every_reading():
    c = make_client()
    post(c, normal_reading(minute=1))
    stored = c.get("/patients/P001/readings", headers=auth(c)).get_json()[-1]
    assert 0.33 < stored["confidence"] <= 1 and stored["level"] == "none"
