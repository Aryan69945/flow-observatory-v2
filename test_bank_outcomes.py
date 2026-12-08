from banking.outcomes import OutcomeWindow


def test_external_forecast_depends_on_observed_responses():
    window = OutcomeWindow()
    assert window.snapshot(100)["score"] is None
    for tick in range(40, 100):
        window.observe(tick, "/v1/demo/check-reference", 200)
    assert window.snapshot(100)["score"] == 0
    window.observe(100, "/v1/demo/check-reference", 422)
    assert window.snapshot(100)["score"] == 0
    for _ in range(8):
        window.observe(101, "/v1/login", 401)
    high = window.snapshot(101)
    assert high["login"] == 8 and 0.98 < high["score"] < 1
    assert window.snapshot(162)["score"] is None
    for _ in range(4):
        window.observe(162, "/v1/demo/statement-preview", 429)
    assert window.snapshot(162)["limited"] == 4
