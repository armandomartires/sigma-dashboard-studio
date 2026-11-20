import pytest

from ax206_dashboard import browser_launch


def test_browser_launcher_uses_the_running_service_address(monkeypatch, tmp_path):
    record = {'version': 1, 'pid': 123, 'port': 60224}
    monkeypatch.setattr(browser_launch, 'service_pid', lambda: 123)
    monkeypatch.setattr(browser_launch, '_known_folder', lambda _: tmp_path)
    monkeypatch.setattr(browser_launch, 'read_json', lambda path: record)
    checked = []

    class Connection:
        status = 200

        def __init__(self, host, port, *, timeout):
            checked.append((host, port))

        def request(self, method, resource):
            assert (method, resource) == ('GET', '/')

        def getresponse(self):
            return self

        def read(self, count):
            return b'<title>AX206 Studio</title>'

        def close(self):
            pass

    monkeypatch.setattr(browser_launch, 'HTTPConnection', Connection)
    assert browser_launch.browser_url() == 'http://127.0.0.1:60224/'
    assert checked == [('127.0.0.1', 60224)]
    record['pid'] = 456
    with pytest.raises(OSError, match='current browser address'):
        browser_launch.browser_url()
    assert checked == [('127.0.0.1', 60224)]
