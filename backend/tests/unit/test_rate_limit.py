from app.api.rate_limit import SlidingWindowLimiter


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_reports_retry_after() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(clock)
    assert [limiter.check("k", 3, 60) for _ in range(3)] == [None, None, None]
    retry = limiter.check("k", 3, 60)
    assert retry is not None
    assert 0 < retry <= 60


def test_window_slides() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(clock)
    limiter.check("k", 1, 60)
    assert limiter.check("k", 1, 60) is not None

    clock.now += 30
    retry = limiter.check("k", 1, 60)
    assert retry == 30

    clock.now += 31
    assert limiter.check("k", 1, 60) is None


def test_keys_are_independent() -> None:
    limiter = SlidingWindowLimiter(Clock())
    assert limiter.check("a", 1, 60) is None
    assert limiter.check("a", 1, 60) is not None
    assert limiter.check("b", 1, 60) is None


def test_blocked_attempts_do_not_extend_the_block() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(clock)
    limiter.check("k", 1, 60)
    for _ in range(50):
        clock.now += 1
        limiter.check("k", 1, 60)
    clock.now += 11
    assert limiter.check("k", 1, 60) is None


def test_stale_keys_are_pruned() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(clock)
    for i in range(999):
        limiter.check(f"old-{i}", 5, 60)
    clock.now += 120
    limiter.check("fresh", 5, 60)  # the 1000th call triggers pruning
    assert set(limiter._hits) == {"fresh"}
