from banking.activity import ActivityWindow
from banking.request_pressure import PressureForecast, PressureWindow


def test_current_index_covers_quiet_time_and_expires_real_rejections():
    w = ActivityWindow()
    assert w.sample(100)["score"] == 0.01
    for _ in range(55):
        w.observe(102, "/v1/ledger", 200)
    w.observe(102, "/v1/login", 401)
    assert w.sample(103)["score"] == 0.01
    for _ in range(18):
        w.observe(115, "/v1/demo/signup-preview", 422)
    assert w.sample(115)["score"] == 17 / 18
    assert w.sample(125)["score"] == 0.01 and w.sample(125)["requests"] == 0


def test_counts_same_kind_only_inside_lookback():
    w = PressureWindow()
    assert w.observe(10, "/v1/login", 401) == 1
    assert w.observe(11, "/v1/demo/statement-preview", 429) == 1
    assert w.observe(12, "/other", 401) == 1
    assert w.observe(13, "/v1/login", 401) == 2
    assert w.observe(20, "/v1/ledger", 200) == 1


def test_busy_reads_and_typo_vs_repeated_rejections():
    f = PressureForecast()
    for i in range(32):
        f.observe((100 + i / 20, "/v1/ledger", 200), 100 + i / 20)
    f.observe((103, "/v1/login", 401), 103.1)
    lower = f.snapshot(104)["score"]
    f.observe((104, "/v1/login", 200), 104.2)
    assert f.snapshot(105)["score"] == lower
    f.observe((106, "/v1/login", 401), 106.1)
    assert f.snapshot(107)["score"] > lower
    assert f.snapshot(166.1) is None
