from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models import RankedResult
from ranker import FAIL_ANTIBOT, FAIL_NAV, _read_bodies


class DemoHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        if self.path == "/bs4":
            body = """
            <html><body><main>
            <h1>VAV HVAC technical guide</h1>
            <p>VAV is a variable air volume HVAC air-side system used in commercial buildings.</p>
            <p>It controls zone airflow to match cooling or heating load, improving comfort and fan energy efficiency.</p>
            </main></body></html>
            """
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
            return
        if self.path == "/nav":
            links = "".join([f"<a href='/x{i}'>广告 导航 采购 报价 优惠 链接{i}</a>" for i in range(30)])
            body = f"<html><body>{links}</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
            return
        if self.path == "/forbidden":
            self.send_response(403)
            self.end_headers()
            self.wfile.write(b"Forbidden")
            return
        self.send_response(404)
        self.end_headers()


def _result(url: str) -> RankedResult:
    return RankedResult(
        title="VAV HVAC",
        url=url,
        domain="127.0.0.1",
        snippet="",
        source_engine="test",
        rank_in_engine=1,
        source_type="test",
        relevance_score=1.0,
    )


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), DemoHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        good = _result(base + "/bs4")
        nav = _result(base + "/nav")
        forbidden = _result(base + "/forbidden")
        _read_bodies([good, nav, forbidden], timeout=3)

        assert good.body_read_ok, good.read_error
        assert good.read_method in {"trafilatura", "readability-lxml", "beautifulsoup"}, good.read_method
        assert not nav.body_read_ok
        assert nav.read_error_category == FAIL_NAV, nav.read_error_category
        assert not forbidden.body_read_ok
        assert forbidden.read_error_category == FAIL_ANTIBOT, forbidden.read_error_category
        print("body reader fallback test passed")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
