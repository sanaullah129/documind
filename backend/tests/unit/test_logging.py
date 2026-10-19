import json
import logging

from app.core.logging import JsonFormatter, configure_logging, request_id_ctx


def make_record(msg: str, exc_info: object = None) -> logging.LogRecord:
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, None, exc_info)  # type: ignore[arg-type]


def test_json_formatter_includes_request_id() -> None:
    token = request_id_ctx.set("abc123")
    try:
        out = json.loads(JsonFormatter().format(make_record("hello")))
    finally:
        request_id_ctx.reset(token)
    assert out["message"] == "hello"
    assert out["level"] == "INFO"
    assert out["request_id"] == "abc123"


def test_json_formatter_includes_exception() -> None:
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        out = json.loads(JsonFormatter().format(make_record("err", sys.exc_info())))
    assert "ValueError: boom" in out["exc_info"]


def test_json_formatter_promotes_extra_fields() -> None:
    record = make_record("done")
    record.duration_ms = 12.5
    record.http_status = 200
    out = json.loads(JsonFormatter().format(record))
    assert out["duration_ms"] == 12.5
    assert out["http_status"] == 200
    assert "args" not in out
    assert "levelno" not in out


def test_json_formatter_stringifies_unserialisable_extras() -> None:
    record = make_record("x")
    record.thing = object()
    assert "object" in json.loads(JsonFormatter().format(record))["thing"]


def test_configure_logging_sets_level() -> None:
    configure_logging("debug")
    root = logging.getLogger()
    assert root.level == logging.DEBUG
    assert any(isinstance(h.formatter, JsonFormatter) for h in root.handlers)


def test_configure_logging_is_idempotent_and_keeps_foreign_handlers() -> None:
    foreign = logging.NullHandler()
    root = logging.getLogger()
    root.addHandler(foreign)
    try:
        configure_logging("info")
        configure_logging("info")
        ours = [h for h in root.handlers if isinstance(h.formatter, JsonFormatter)]
        assert len(ours) == 1
        assert foreign in root.handlers
    finally:
        root.removeHandler(foreign)
