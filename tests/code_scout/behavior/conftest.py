import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture
def endpoint():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            server = self.server
            server.calls += 1
            server.authorization = self.headers.get("Authorization")
            status, body = server.response
            if server.delay:
                time.sleep(server.delay)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Location", "/never-follow")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def do_POST(self):
            self.server.mutations += 1
            self.do_GET()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.response = (200, b'{"items":[1,2],"ignored":"Bearer private-token"}')
    server.delay = server.calls = server.mutations = 0
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
