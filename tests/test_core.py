import http.server
import os
import tempfile
import threading
import unittest
from unittest import mock

import pandas as pd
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


class CoreFeatureTests(unittest.TestCase):
    def test_pdf_url_validation_allows_query_and_fragment(self):
        self.assertTrue(
            core._is_pdf_source("https://example.test/document.pdf?token=abc#page=2")
        )
        self.assertFalse(core._is_pdf_source("https://example.test/document.txt"))

    def test_visual_line_extraction_orders_words_and_groups_lines(self):
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((200, 72), "world")
            page.insert_text((72, 72), "Hello")
            page.insert_text((72, 100), "Again")

            self.assertEqual(
                core._extract_visual_lines(page),
                ["Hello world", "Again"],
            )

    def test_image_only_pdf_is_marked_as_needing_ocr(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf_path = os.path.join(directory, "scan.pdf")
            with pymupdf.open() as document:
                page = document.new_page()
                pixmap = pymupdf.Pixmap(
                    pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0
                )
                pixmap.clear_with(255)
                page.insert_image(page.rect, pixmap=pixmap)
                document.save(pdf_path)

            pages, needs_ocr, warnings = core._parse_pdf(pdf_path)

            self.assertEqual(pages, [[]])
            self.assertTrue(needs_ocr)
            self.assertEqual(warnings, [])

    def test_process_batch_retries_a_timed_out_pdf(self):
        source = "https://example.test/retry.pdf"
        logs = []
        with mock.patch.object(
            core.WORKER,
            "parse",
            side_effect=[
                (None, True, "Timed out after 1 seconds.", False, []),
                ([["Recovered line"]], False, None, False, []),
            ],
        ) as parse:
            results = core.process_batch(
                [source],
                seconds_to_wait=1,
                stop_event=threading.Event(),
                log_fn=logs.append,
                retry_timeout=10,
            )

        self.assertEqual(results[source], [["Recovered line"]])
        self.assertEqual(parse.call_count, 2)
        self.assertTrue(any("Retrying" in message for message in logs))
        self.assertTrue(any("Recovered 1" in message for message in logs))

    def test_run_extraction_uses_first_duplicate_row_and_writes_failed_report(self):
        with tempfile.TemporaryDirectory() as directory:
            input_path = os.path.join(directory, "input.xlsx")
            output_path = os.path.join(directory, "output.csv")
            success_url = "https://example.test/success.pdf"
            failed_url = "https://example.test/failure.pdf"
            pd.DataFrame(
                [
                    {"PDF_URL": success_url, "item": "first"},
                    {"PDF_URL": success_url, "item": "second"},
                    {"PDF_URL": failed_url, "item": "third"},
                ]
            ).to_excel(input_path, index=False)

            def fake_process_batch(
                urls,
                seconds_to_wait,
                stop_event,
                log_fn,
                retry_timeout=0,
                result_fn=None,
            ):
                results = {
                    success_url: [["Line one", "Line two"]],
                    failed_url: None,
                }
                if result_fn is not None:
                    result_fn(success_url, results[success_url], None, False)
                    result_fn(failed_url, None, "Invalid PDF", False)
                return {source: results[source] for source in urls}

            failures = []
            completions = []
            with mock.patch.object(core, "process_batch", side_effect=fake_process_batch):
                core.run_extraction(
                    {
                        "input_path": input_path,
                        "output_path": output_path,
                        "url_column": "PDF_URL",
                        "timeout": 5,
                        "retry_timeout": 20,
                        "batch_size": 10,
                    },
                    threading.Event(),
                    lambda _message: None,
                    lambda _done, _total: None,
                    lambda **status: completions.append(status),
                    failure_fn=lambda source, reason: failures.append((source, reason)),
                )

            output = pd.read_csv(output_path)
            failed_report = pd.read_excel(
                os.path.join(directory, "output_failed.xlsx"),
                sheet_name="Failed PDFs",
            )
            self.assertEqual(len(output), 2)
            self.assertEqual(output["item"].tolist(), ["first", "first"])
            self.assertEqual(output["line_data"].tolist(), ["Line one", "Line two"])
            self.assertEqual(failed_report["PDF_URL"].tolist(), [failed_url])
            self.assertEqual(failed_report["comment"].tolist(), ["Invalid PDF"])
            self.assertEqual(failures, [(failed_url, "Invalid PDF")])
            self.assertEqual(completions, [{"success": True}])
