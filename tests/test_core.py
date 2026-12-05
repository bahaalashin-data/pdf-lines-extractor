import http.server
import os
import tempfile
import threading
import unittest

import pymupdf

import core


class DelayedPDFHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.request_received.set()
        self.server.release_response.wait(timeout=5)

        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(self.server.pdf_data)))
            self.end_headers()
            self.wfile.write(self.server.pdf_data)
        except OSError:
            pass


class CoreTimeoutTests(unittest.TestCase):
    def test_timeout_stops_slow_pdf_and_processes_next_file(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = os.path.join(directory, "local.pdf")
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((72, 72), "Local PDF content")
                pdf_data = document.tobytes()
                document.save(pdf_path)
            next_pdf_path = os.path.join(directory, "next.pdf")
            with open(next_pdf_path, "wb") as pdf_file:
                pdf_file.write(pdf_data)

            server = http.server.ThreadingHTTPServer(
                ("127.0.0.1", 0), DelayedPDFHandler
            )
            server.daemon_threads = True
            server.pdf_data = pdf_data
            server.request_received = threading.Event()
            server.release_response = threading.Event()
            server_thread = threading.Thread(
                target=server.serve_forever,
                daemon=True,
            )
            server_thread.start()

            slow_url = f"http://127.0.0.1:{server.server_port}/slow.pdf"
            logs = []
            try:
                results = core.process_batch(
                    [pdf_path, slow_url, next_pdf_path],
                    seconds_to_wait=2,
                    stop_event=threading.Event(),
                    log_fn=logs.append,
                )
                self.assertTrue(server.request_received.is_set())
                self.assertIsNone(results[slow_url])
                self.assertTrue(results[pdf_path])
                self.assertTrue(results[next_pdf_path])
                self.assertTrue(any("Timeout" in message for message in logs))
            finally:
                server.release_response.set()
                server.shutdown()
                server.server_close()
