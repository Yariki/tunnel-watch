from app.logs import parse_log, redact, signature
from app.security import seal, unseal


def test_redaction_and_exception_analysis():
    line = "2026-12-09T12:00:00.123456789Z ERROR password=hunter2 token=abc https://user:password@db failed"
    at, level, message, digest = parse_log(line)
    assert level == "error" and at.microsecond == 123456
    assert "hunter2" not in message and "abc" not in message and ":password@" not in message
    assert "Bearer abc" not in redact("Authorization: Bearer abc")
    assert len(digest) == 64
    assert signature("Error for job 123") == signature("Error for job 456")


def test_vault_round_trip_and_ciphertext_randomization():
    value = {"private_key": "private", "passphrase": "secret"}
    first, second = seal(value), seal(value)
    assert first != second
    assert "private" not in first
    assert unseal(first) == value
