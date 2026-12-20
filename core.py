"""PDF parsing, timeout handling, batching, and output writing."""

import gc
import os
import statistics
import subprocess
import warnings
from concurrent.futures import ProcessPoolExecutor, TimeoutError as FutureTimeout
from concurrent.futures.process import BrokenProcessPool
from urllib.parse import urlparse

try:
    import pymupdf as fitz
except ImportError:
    import fitz

try:
    import Customs
    CUSTOMS_IMPORT_ERROR = None
except Exception as error:
    Customs = None
    CUSTOMS_IMPORT_ERROR = str(error)


def _extract_visual_lines(page):
    positioned_words = []
    word_heights = []
    for word in page.get_text("words", sort=False):
        text = word[4].strip()
        if not text:
            continue
        rect = fitz.Rect(word[:4]) * page.rotation_matrix
        positioned_words.append(((rect.y0 + rect.y1) / 2, rect.x0, text))
        word_heights.append(rect.height)

    if not positioned_words:
        return []

    line_tolerance = max(2.0, statistics.median(word_heights) * 0.35)
    positioned_words.sort(key=lambda word: (word[0], word[1]))

    grouped_words = []
    line_center = None
    for center_y, x, text in positioned_words:
        if line_center is None or center_y - line_center > line_tolerance:
            grouped_words.append([])
            line_center = center_y
        grouped_words[-1].append((x, text))

    return [
        " ".join(text for _, text in sorted(line, key=lambda word: word[0]))
        for line in grouped_words
    ]


def _parse_pdf(source):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            pdf_content = Customs.Get_local_pdf(source)
        except Exception:
            pdf_content = Customs.Get_URL_PDF(source)

        if hasattr(pdf_content, "getvalue"):
            pdf_content = pdf_content.getvalue()

        with fitz.open(stream=pdf_content, filetype="pdf") as document:
            pages = [_extract_visual_lines(page) for page in document]
            is_image_scan = (
                not any(pages)
                and any(page.get_images(full=True) for page in document)
            )

    warning_messages = [
        f"{warning.category.__name__}: {warning.message}"
        for warning in caught
    ]
    return pages, is_image_scan, warning_messages


def _is_pdf_source(source):
    source_text = str(source).strip()
    parsed = urlparse(source_text)
    if parsed.scheme.lower() in {"http", "https"}:
        return parsed.path.lower().endswith(".pdf")
    return source_text.lower().endswith(".pdf")


def _kill_pid_tree(pid):
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        )
    else:
        try:
            os.kill(pid, 9)
        except ProcessLookupError:
            pass


def _stop_executor(executor):
    if executor is None:
        return
    processes = list(getattr(executor, "_processes", {}).values())
    for process in processes:
        pid = getattr(process, "pid", None)
        if pid is not None:
            _kill_pid_tree(pid)
    executor.shutdown(wait=False, cancel_futures=True)


class ParserWorker:
    """A single parser process, restarted after a timeout or crash."""

    def __init__(self):
        self.executor = None
        self.closed = False

    def start(self):
        self.stop()
        if self.closed:
            return
        self.executor = ProcessPoolExecutor(max_workers=1)
        try:
            self.executor.submit(_warmup).result(timeout=120)
        except Exception as error:
            self.stop()
            raise RuntimeError(
                f"PDF parser could not start: {type(error).__name__}: {error}"
            ) from error

    def stop(self, permanent=False):
        if permanent:
            self.closed = True
        executor, self.executor = self.executor, None
        _stop_executor(executor)

    def parse(self, source, timeout):
        if not _is_pdf_source(source):
            return None, False, "FileDataError: Failed to open stream", False, []
        if self.closed:
            return None, False, "PDF parser is unavailable.", False, []
        try:
            if self.executor is None:
                self.start()
            future = self.executor.submit(_parse_pdf, source)
            pages, needs_ocr, warning_messages = future.result(timeout=timeout)
            if pages and any(pages):
                return pages, False, None, needs_ocr, warning_messages
            if needs_ocr:
                return (
                    None,
                    False,
                    "PDF contains scanned images and requires OCR.",
                    True,
                    warning_messages,
                )
            return None, False, "PDF contains no extractable text.", False, warning_messages
        except FutureTimeout:
            self.start()
            return None, True, f"Timed out after {timeout} seconds.", False, []
        except BrokenProcessPool:
            self.start()
            return (
                None,
                False,
                "PDF parser process crashed and was restarted.",
                False,
                [],
            )
        except Exception as error:
            return None, False, f"{type(error).__name__}: {error}", False, []


def _warmup():
    return True


WORKER = ParserWorker()


def shutdown_worker():
    """Stop the parser process permanently, for application shutdown."""
    WORKER.stop(permanent=True)


def process_batch(
    pdf_urls,
    seconds_to_wait,
    stop_event,
    log_fn,
    retry_timeout=0,
    result_fn=None,
):
    """Parse URLs, optionally retrying timeouts, and return URL-to-pages results."""
    results = {}
    recovered = 0
    timed_out_count = 0
    try:
        for source in pdf_urls:
            if stop_event.is_set():
                break

            content, timed_out, error, _, warning_messages = WORKER.parse(
                source, seconds_to_wait
            )
            for warning_message in warning_messages:
                log_fn(f"WARNING: {warning_message}")

            if timed_out and retry_timeout > 0 and not stop_event.is_set():
                log_fn(
                    f"Retrying timed-out PDF with {retry_timeout}s timeout: {source}"
                )
                content, retry_timed_out, error, _, warning_messages = (
                    WORKER.parse(source, retry_timeout)
                )
                for warning_message in warning_messages:
                    log_fn(f"WARNING: {warning_message}")
                if content:
                    recovered += 1
                    error = None
                    timed_out = False
                else:
                    timed_out = retry_timed_out
                    if retry_timed_out:
                        error = f"Timed out again after {retry_timeout} seconds."

            if timed_out:
                timed_out_count += 1
                log_fn(f"  Timeout: {source}")
            if error:
                log_fn(f"  Error on {source}: {error}")
            results[source] = content
            if result_fn is not None:
                result_fn(source, content, error, timed_out)

        if recovered:
            log_fn(f"Recovered {recovered} timed-out file(s) on retry.")
        if timed_out_count:
            log_fn(f"{timed_out_count} file(s) timed out after retry.")
    finally:
        WORKER.stop()
    return results


def run_extraction(
    params,
    stop_event,
    log_fn,
    progress_fn,
    done_fn,
    failure_fn=None,
    stats_fn=None,
):
    """Run extraction on a background thread, reporting status through callbacks."""
    import pandas as pd

    try:
        input_path = params["input_path"]
        output_path = params["output_path"]
        url_column = params["url_column"]
        seconds_to_wait = params["timeout"]
        retry_timeout = params.get("retry_timeout", 20)
        batch_size = params["batch_size"]
        failed_output = os.path.splitext(output_path)[0] + "_failed.xlsx"

        input_abs = os.path.normcase(os.path.abspath(input_path))
        if input_abs in {
            os.path.normcase(os.path.abspath(output_path)),
            os.path.normcase(os.path.abspath(failed_output)),
        }:
            raise ValueError("Input and output files must be different.")
        if seconds_to_wait < 1 or retry_timeout < 0 or batch_size < 1:
            raise ValueError(
                "Timeout must be at least 1, retry timeout cannot be negative, "
                "and batch size must be at least 1."
            )

        if Customs is None:
            raise RuntimeError(
                f"Could not import the Customs module: {CUSTOMS_IMPORT_ERROR}"
            )
        if not os.path.exists(input_path):
            raise FileNotFoundError(f"Input file not found: {input_path}")

        log_fn("Reading input file...")
        df_input = pd.read_excel(input_path, dtype=str)
        if url_column not in df_input.columns:
            raise ValueError(
                f"Column '{url_column}' not found. Available columns: "
                f"{', '.join(map(str, df_input.columns))}"
            )
        reserved_columns = {"page", "line", "line_data"}
        conflicting_columns = reserved_columns.intersection(df_input.columns)
        if conflicting_columns:
            raise ValueError(
                "Input file uses reserved output columns: "
                f"{', '.join(sorted(conflicting_columns))}."
            )

        groups = {
            source: group
            for source, group in df_input.groupby(url_column, sort=False)
            if pd.notna(source)
        }
        unique_pdfs = list(groups)
        total = len(unique_pdfs)
        log_fn(f"Total unique PDFs to process: {total}")
        counts = {"done": 0, "ok": 0, "failed": 0, "timeouts": 0}
        progress_fn(0, total)
        if stats_fn is not None:
            stats_fn(0, total, 0, 0, 0)

        output_columns = list(df_input.columns) + ["page", "line", "line_data"]
        if os.path.exists(output_path):
            os.remove(output_path)
        if os.path.exists(failed_output):
            os.remove(failed_output)
        pd.DataFrame(columns=output_columns).to_csv(
            output_path, index=False, encoding="utf-8-sig"
        )
        with pd.ExcelWriter(failed_output, engine="openpyxl") as writer:
            pd.DataFrame(columns=[url_column, "comment"]).to_excel(
                writer, sheet_name="Failed PDFs", index=False
            )

        failures_written = 0
        for start in range(0, total, batch_size):
            if stop_event.is_set():
                break

            batch_urls = unique_pdfs[start:start + batch_size]
            batch_errors = {}
            reported = set()

            def on_result(source, content, error, timed_out):
                if source in reported:
                    return
                reported.add(source)
                counts["done"] += 1
                if content:
                    counts["ok"] += 1
                else:
                    counts["failed"] += 1
                    error = error or "PDF text extraction failed."
                    batch_errors[source] = error
                    if failure_fn is not None:
                        failure_fn(str(source), error)
                if timed_out:
                    counts["timeouts"] += 1
                progress_fn(counts["done"], total)
                if stats_fn is not None:
                    stats_fn(
                        counts["done"],
                        total,
                        counts["ok"],
                        counts["failed"],
                        counts["timeouts"],
                    )

            batch_results = process_batch(
                batch_urls,
                seconds_to_wait,
                stop_event,
                log_fn,
                retry_timeout=retry_timeout,
                result_fn=on_result,
            )

            for source, content in batch_results.items():
                if source not in reported:
                    fallback_error = (
                        None if content else "PDF text extraction failed."
                    )
                    on_result(source, content, fallback_error, False)

            batch_rows = []
            failed_rows = []
            for source in batch_urls:
                if source not in batch_results:
                    continue
                content = batch_results[source]
                input_row = groups[source].iloc[0].to_dict()
                if content:
                    for page_index, page_lines in enumerate(content):
                        for line_index, line_text in enumerate(page_lines):
                            new_row = input_row.copy()
                            new_row.update(
                                {
                                    "page": page_index,
                                    "line": line_index,
                                    "line_data": line_text,
                                }
                            )
                            batch_rows.append(new_row)
                else:
                    failed_rows.append(
                        {
                            url_column: source,
                            "comment": batch_errors.get(
                                source, "PDF text extraction failed."
                            ),
                        }
                    )

            if batch_rows:
                pd.DataFrame(batch_rows).to_csv(
                    output_path,
                    mode="a",
                    index=False,
                    header=False,
                    encoding="utf-8-sig",
                )
            if failed_rows:
                with pd.ExcelWriter(
                    failed_output,
                    engine="openpyxl",
                    mode="a",
                    if_sheet_exists="overlay",
                ) as writer:
                    pd.DataFrame(failed_rows).to_excel(
                        writer,
                        sheet_name="Failed PDFs",
                        index=False,
                        header=False,
                        startrow=failures_written + 1,
                    )
                failures_written += len(failed_rows)

            del batch_results, batch_rows
            gc.collect()
            log_fn(
                f"Progress: {counts['done']}/{total} saved to "
                f"{os.path.basename(output_path)}"
            )

        status = (
            f"Stopped. {counts['done']}/{total} processed."
            if stop_event.is_set()
            else "Done!"
        )
        log_fn(status)
        done_fn(success=not stop_event.is_set())
    except Exception as error:
        log_fn(f"ERROR: {type(error).__name__}: {error}")
        done_fn(success=False)
