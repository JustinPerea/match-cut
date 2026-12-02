import pytest

from matchcut import http, pipeline


@pytest.mark.parametrize("url", ["http://example.org/a.jpg", "ftp://example.org/a.jpg", "file:///etc/passwd",
                                 "https://localhost/a.jpg", "https://127.0.0.1/a.jpg", "https://10.0.0.5/a.jpg",
                                 "https://169.254.169.254/latest/meta-data", "https://[::1]/a.jpg"])
def test_check_url_refuses(url):
    with pytest.raises((http.UnsafeUrl, http.HttpError)):
        http.check_url(url)


def test_redact_keys():
    s = "HTTPError: 403 for url: https://api.europeana.eu/x?query=coin&wskey=abc123&rows=3 and api_key=zzz"
    r = pipeline.redact(s)
    assert "abc123" not in r and "zzz" not in r and "query=coin" in r


def test_user_agent_is_generic(monkeypatch):
    monkeypatch.delenv("MATCH_CUT_CONTACT", raising=False)
    ua = http.user_agent()
    assert ua.startswith("match-cut/") and "@" not in ua and "python-requests" not in ua


def test_check_peer_refuses_private(monkeypatch):
    class Sock:
        def getpeername(self):
            return ("127.0.0.1", 443)

    class Conn:
        sock = Sock()

    class Raw:
        connection = Conn()

    class R:
        raw = Raw()
        url = "https://example.org/x"
        is_redirect = False

        def close(self):
            pass

    with pytest.raises(http.UnsafeUrl):
        http.check_peer(R())
