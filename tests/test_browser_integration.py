import http.server
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uiautomation as auto


_RUN_INTEGRATION = os.environ.get('UIAUTOMATION_RUN_BROWSER_INTEGRATION') == '1'
_BROWSER_KIND = os.environ.get('UIAUTOMATION_BROWSER', 'chrome').lower()
_TITLE = 'UIAutomation Browser Integration {}'.format(os.getpid())


class _BrowserTestServer(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ConnectionResetError):
            return
        super().handle_error(request, client_address)


class BrowserIntegrationSupportTest(unittest.TestCase):
    def test_server_suppresses_connection_reset_error_output(self):
        server = _BrowserTestServer(('127.0.0.1', 0), _PageHandler)
        self.addCleanup(server.server_close)

        with mock.patch('sys.exc_info', return_value=(ConnectionResetError, ConnectionResetError(), None)):
            with mock.patch.object(http.server.ThreadingHTTPServer, 'handle_error') as parent_handler:
                server.handle_error(None, None)

        parent_handler.assert_not_called()


class _PageHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        page_name = self.path.rsplit('/', 1)[-1] or 'first'
        body = (
            '<!doctype html><html><head><title>{}</title></head>'
            '<body><main><h1>{}</h1><a href="/second">Second</a></main></body></html>'
        ).format(_TITLE, page_name)
        encoded = body.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        pass


def _browser_path(kind):
    configured = os.environ.get('UIAUTOMATION_BROWSER_PATH')
    if configured:
        return configured
    candidates = {
        'chrome': (
            r'C:\Program Files\Google\Chrome\Application\chrome.exe',
            r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
        ),
        'edge': (
            r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        ),
        'firefox': (
            r'C:\Program Files\Mozilla Firefox\firefox.exe',
            r'C:\Program Files (x86)\Mozilla Firefox\firefox.exe',
        ),
    }
    for candidate in candidates.get(kind, ()):
        if Path(candidate).is_file():
            return candidate
    return None


@unittest.skipUnless(_RUN_INTEGRATION, 'set UIAUTOMATION_RUN_BROWSER_INTEGRATION=1 to run browser integration tests')
class BrowserIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if _BROWSER_KIND not in ('chrome', 'edge', 'firefox'):
            raise ValueError('UIAUTOMATION_BROWSER must be "chrome", "edge", or "firefox".')

        cls.browser_path = _browser_path(_BROWSER_KIND)
        if not cls.browser_path:
            raise unittest.SkipTest('No {} executable was found.'.format(_BROWSER_KIND))

        cls.temp_dir = tempfile.TemporaryDirectory(prefix='uiautomation-browser-test-')
        cls.server = _BrowserTestServer(('127.0.0.1', 0), _PageHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        cls.base_url = 'http://127.0.0.1:{}/first'.format(cls.server.server_port)

        launch_args = [
            cls.browser_path,
        ]
        if _BROWSER_KIND == 'firefox':
            launch_args.extend([
                '-no-remote',
                '-profile',
                cls.temp_dir.name,
                '-new-window',
                cls.base_url,
            ])
        else:
            launch_args.extend([
                '--user-data-dir={}'.format(cls.temp_dir.name),
                '--no-first-run',
                '--no-default-browser-check',
                '--force-renderer-accessibility',
                '--new-window',
                cls.base_url,
            ])
        cls.process = subprocess.Popen(
            launch_args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        cls.addClassCleanup(cls.temp_dir.cleanup)
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls._shutdown_browser)

        deadline = time.monotonic() + 20
        while True:
            try:
                if _BROWSER_KIND == 'firefox':
                    window = auto.WindowControl(
                        searchDepth=1,
                        ClassName='MozillaWindowClass',
                        SubName=_TITLE,
                    )
                    if not window.Exists(1, 0.1):
                        raise LookupError('Firefox integration window is not ready.')
                    cls.browser = auto.Browser(window, profile=auto.FIREFOX_PROFILE)
                else:
                    factory = auto.Chrome if _BROWSER_KIND == 'chrome' else auto.Edge
                    cls.browser = factory(title=_TITLE, timeout=1, search_interval=0.1)
                break
            except LookupError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)

    @classmethod
    def _shutdown_browser(cls):
        if cls.process.poll() is None:
            cls.process.terminate()
            try:
                cls.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.process.kill()
                cls.process.wait(timeout=10)
        cls.server.shutdown()
        cls.server_thread.join(timeout=5)

    def test_factory_navigation_and_document_accessibility(self):
        self.assertIsNotNone(self.browser.get_current_document())
        self.assertIn('first', self.browser.get_all_text().lower())
        self.assertTrue(any(link.Name == 'Second' for link in self.browser.get_all_links()))
        self.assertTrue(
            self.browser.navigate(
                self.base_url.replace('/first', '/second'),
                timeout=15,
                interval=0.2,
                stable_samples=2,
            )
        )
        self.assertIn('/second', self.browser.get_current_url())
        self.assertTrue(
            self.browser.back(
                timeout=15,
                interval=0.2,
                stable_samples=2,
            )
        )
        self.assertIn('/first', self.browser.get_current_url())
        self.assertTrue(
            self.browser.forward(
                timeout=15,
                interval=0.2,
                stable_samples=2,
            )
        )
        self.assertIn('/second', self.browser.get_current_url())
        started_at = time.monotonic()
        self.assertFalse(
            self.browser.forward(
                timeout=15,
                interval=0.2,
                stable_samples=2,
                no_change_timeout=1,
            )
        )
        self.assertLess(time.monotonic() - started_at, 2)
        self.assertTrue(
            self.browser.back(
                timeout=15,
                interval=0.2,
                stable_samples=2,
            )
        )
        self.assertIn('/first', self.browser.get_current_url())
        javascript_title = '{} JS Complete'.format(_TITLE)
        self.assertTrue(
            self.browser.execute_javascript(
                "document.title = '{}'; void 0".format(javascript_title)
            )
        )
        deadline = time.monotonic() + 5
        while javascript_title not in self.browser.window.Name:
            if time.monotonic() >= deadline:
                self.fail('javascript: URL did not update the browser window title.')
            time.sleep(0.1)

        console_title = '{} Console JS Complete'.format(_TITLE)
        self.assertTrue(
            self.browser.execute_javascript(
                "(() => {{ document.title = '{}'; }})();".format(console_title),
                method='console',
                console_open_wait=1,
            )
        )
        deadline = time.monotonic() + 5
        while console_title not in self.browser.window.Name:
            if time.monotonic() >= deadline:
                self.fail('DevTools console JavaScript did not update the browser window title.')
            time.sleep(0.1)

        started_at = time.monotonic()
        self.assertTrue(
            self.browser.reload(
                timeout=15,
                interval=0.2,
                stable_samples=2,
            )
        )
        self.assertLess(time.monotonic() - started_at, 2)


if __name__ == '__main__':
    unittest.main()
