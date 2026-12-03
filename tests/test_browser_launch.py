import pytest

from ax206_dashboard import browser_launch


@pytest.mark.parametrize('title', [b'AX206 Studio', b'AX206 Dashboard Studio'])
def test_browser_launcher_uses_the_running_service_address(monkeypatch, tmp_path, title):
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
            return b'<title>' + title + b'</title>'

        def close(self):
            pass

    monkeypatch.setattr(browser_launch, 'HTTPConnection', Connection)
    assert browser_launch.browser_url() == 'http://127.0.0.1:60224/'
    assert checked == [('127.0.0.1', 60224)]
    record['pid'] = 456
    with pytest.raises(OSError, match='current browser address'):
        browser_launch.browser_url()
    assert checked == [('127.0.0.1', 60224)]


@pytest.mark.parametrize('args, expected', [([], ['tray', 'studio']), (['--print-url'], [])])
def test_only_interactive_browser_launch_starts_the_tray(monkeypatch, capsys, args, expected):
    calls = []
    monkeypatch.setattr(browser_launch, 'os', type('Windows', (), {'name': 'nt'})())
    monkeypatch.setattr(browser_launch.sys, 'argv', ['browser_launch', *args])
    monkeypatch.setattr(browser_launch, 'start_tray', lambda: calls.append('tray'))
    monkeypatch.setattr(browser_launch, 'open_studio', lambda: calls.append('studio'))
    monkeypatch.setattr(browser_launch, 'browser_url', lambda: 'http://127.0.0.1:8765/')
    monkeypatch.setattr(browser_launch, 'desktop_preferences', lambda: None)
    assert browser_launch.main() == 0
    assert calls == expected
    assert capsys.readouterr().out.strip() == ('http://127.0.0.1:8765/' if args else '')


@pytest.mark.parametrize(('tray_ready', 'expected'), [(True, ['tray']), (False, ['tray', 'studio'])])
def test_minimized_launch_falls_back_to_browser_if_tray_cannot_start(monkeypatch, tray_ready, expected):
    calls = []
    monkeypatch.setattr(browser_launch, 'os', type('Windows', (), {'name': 'nt'})())
    monkeypatch.setattr(browser_launch.sys, 'argv', ['browser_launch'])
    monkeypatch.setattr(browser_launch, 'desktop_preferences', lambda: {'start_minimized': True})
    monkeypatch.setattr(browser_launch, 'start_tray', lambda: calls.append('tray'))
    monkeypatch.setattr(browser_launch, 'wait_for_tray', lambda: tray_ready)
    monkeypatch.setattr(browser_launch, 'open_studio', lambda: calls.append('studio'))
    assert browser_launch.main() == 0
    assert calls == expected
