from banking.denial_features import DenialForecast, features, payment_error_group


def event(eid, ended, route="/v1/ledger", status=200, **extra):
    return {
        "id": eid,
        "ended": ended,
        "route": route,
        "status": status,
        "reconstructed": False,
    } | extra


def test_prefix_ignores_future_outcomes_and_resets_at_login():
    first = event(1, 100)
    later = event(2, 110, "/v1/accounts/{uid}", 403)
    assert features([first, later], 101) == features([first], 101)
    assert features([first, later], 110) is None
    fresh = event(4, 120)
    assert features([first, later, event(3, 119, "/v1/login"), fresh], 121) == features(
        [fresh], 121
    )


def test_live_issue_expiry_and_replay_exclusion():
    model = DenialForecast()
    rows = [event(1, 100, reconstructed=True)]
    actors = {"account-5": rows}
    model.observe(actors, 101)
    assert model.snapshot(101) is None
    rows.insert(0, event(2, 102))
    model.observe(actors, 102.2)
    f = model.snapshot(103)
    assert f["event"] == 2 and f["issued"] == 102.2 and 0 <= f["score"] <= 1
    assert model.snapshot(f["expires"]) is None
    rows.insert(0, event(3, 104, onset_blocked=True))
    model.observe(actors, 104.1)
    assert model.snapshot(105) is None


def test_prior_transfer_errors_are_distinct_from_the_denied_read():
    history = [
        event(1, 100),
        event(2, 101, "/v1/transfers", 422),
        event(3, 102),
        event(4, 103, "/v1/transfers", 422),
        event(5, 104),
        event(6, 110, "/v1/accounts/{uid}", 403),
    ]
    assert [payment_error_group(history, at) for at in (100, 102, 104, 110)] == [
        0,
        1,
        2,
        None,
    ]
    assert (
        payment_error_group(
            history[:5] + [event(7, 112, "/v1/login"), event(8, 113)], 113
        )
        == 0
    )
    assert (
        payment_error_group(history[:5] + [event(i, 105 + i) for i in range(8)], 112)
        == 0
    )
