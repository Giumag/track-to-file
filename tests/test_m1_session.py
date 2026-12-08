"""Pure session capability checks; no network or Flask installation required."""
from test_v35_helpers import app


def main():
    token = "ab" * 32
    assert app.session_request_allowed(None, None)
    assert app.session_request_allowed(token, token)
    for invalid in (None, "", "ab", "cd" * 32, "AB" * 32, "é" * 64, token + "\n", token + "," + token):
        assert not app.session_request_allowed(token, invalid)
    print("PASS: desktop session capability rejects missing, incorrect and malformed tokens")


if __name__ == "__main__":
    main()
