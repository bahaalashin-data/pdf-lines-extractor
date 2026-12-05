# reads the excel file, pulls text from each PDF, writes to CSV in batches
# kept separate from gui.py so it can be reused/tested without tkinter

# Customs.py provides the Fitz_Parse_Safe(urls, how="line") PDF parser.

import os
import gc
import multiprocessing
import pickle
import tempfile
import warnings
from multiprocessing.connection import wait

warnings.filterwarnings("ignore")

try:
    import Customs
    CUSTOMS_IMPORT_ERROR = None
except Exception as e:
    # don't crash here - show the error in the log once the user hits Start
    Customs = None
    CUSTOMS_IMPORT_ERROR = str(e)


def _parse_pdf_worker(connection):
    try:
        while True:
            task = connection.recv()
            if task is None:
                break

            url, result_path = task
            try:
                result = Customs.Fitz_Parse_Safe([url], how="line")
                payload = (True, result)
            except Exception as error:
                payload = (False, str(error))

            with open(result_path, "wb") as result_file:
                pickle.dump(payload, result_file)
            connection.send(True)
    finally:
        connection.close()


def _start_parser_worker(context):
    parent_connection, child_connection = context.Pipe()
    process = context.Process(
        target=_parse_pdf_worker,
        args=(child_connection,),
    )
    try:
        process.start()
    except Exception:
        parent_connection.close()
        child_connection.close()
        raise
    child_connection.close()
    return process, parent_connection


def _stop_parser_worker(process, connection, terminate=False):
    if process.is_alive():
        if terminate:
            process.terminate()
        else:
            try:
                connection.send(None)
            except (BrokenPipeError, EOFError, OSError):
                pass
        process.join(timeout=1)

    if process.is_alive():
        process.terminate()
        process.join()
    else:
        process.join()

    connection.close()
    process.close()


def process_batch(pdf_urls, seconds_to_wait, stop_event, log_fn):
    # Reuse one parser process; replace it if a PDF exceeds its timeout.
    results = {}
    context = multiprocessing.get_context("spawn")
    process = None
    connection = None
    try:
        for url in pdf_urls:
            if stop_event.is_set():
                break
            result_path = None
            try:
                if process is None or not process.is_alive():
                    if process is not None:
                        _stop_parser_worker(process, connection, terminate=True)
                        process = connection = None
                    process, connection = _start_parser_worker(context)

                file_descriptor, result_path = tempfile.mkstemp(
                    prefix="pdf-lines-"
                )
                os.close(file_descriptor)

                connection.send((url, result_path))
                ready = wait(
                    [connection, process.sentinel],
                    timeout=seconds_to_wait,
                )

                if connection in ready:
                    connection.recv()
                    with open(result_path, "rb") as result_file:
                        success, payload = pickle.load(result_file)
                    if success and payload and url in payload:
                        results[url] = payload[url]
                    else:
                        results[url] = None
                        if not success:
                            log_fn(f"  Error on {url}: {payload}")
                elif process.sentinel in ready:
                    process.join()
                    results[url] = None
                    log_fn(
                        f"  Error on {url}: parser process exited "
                        f"with code {process.exitcode}"
                    )
                    _stop_parser_worker(process, connection, terminate=True)
                    process = connection = None
                else:
                    _stop_parser_worker(process, connection, terminate=True)
                    process = connection = None
                    results[url] = None
                    log_fn(f"  Timeout: {url}")
            except Exception as error:
                results[url] = None
                log_fn(f"  Error on {url}: {error}")
                if process is not None:
                    _stop_parser_worker(process, connection, terminate=True)
                    process = connection = None
            finally:
                if result_path and os.path.exists(result_path):
                    os.remove(result_path)
            gc.collect()
    finally:
        if process is not None:
            _stop_parser_worker(process, connection)
    return results


def run_extraction(params, stop_event, log_fn, progress_fn, done_fn):
    # runs on a background thread, called from gui.py
    # params: input_path, output_path, url_column, timeout, batch_size
    import pandas as pd  # imported here so a missing dependency shows in the log, not a crash on startup

    try:
        input_path = params["input_path"]
        output_path = params["output_path"]
        url_column = params["url_column"]
        seconds_to_wait = params["timeout"]
        batch_size = params["batch_size"]

        if Customs is None:
            log_fn(f"Could not import the Customs module: {CUSTOMS_IMPORT_ERROR}")
            log_fn("Make sure Customs.py is next to this script (or on your PYTHONPATH).")
            done_fn(success=False)
            return

        if not os.path.exists(input_path):
            log_fn("Input file not found.")
            done_fn(success=False)
            return

        log_fn(f"Reading input file: {input_path}")
        df_input = pd.read_excel(input_path, dtype=str)

        if url_column not in df_input.columns:
            log_fn(f"Column '{url_column}' not found. Available columns: {list(df_input.columns)}")
            done_fn(success=False)
            return

        unique_pdfs = df_input[url_column].dropna().unique()
        total_unique = len(unique_pdfs)
        log_fn(f"Found {total_unique} unique PDF URLs to process")

        if os.path.exists(output_path):
            os.remove(output_path)
            log_fn("Removed the existing output file - starting a clean run")

        for i in range(0, total_unique, batch_size):
            if stop_event.is_set():
                log_fn("Stopped by user.")
                break

            batch_urls = unique_pdfs[i:i + batch_size]
            batch_results = process_batch(batch_urls, seconds_to_wait, stop_event, log_fn)

            # one row per line, original excel columns stay attached
            batch_rows = []
            for url in batch_urls:
                content = batch_results.get(url)
                original_data = df_input[df_input[url_column] == url]

                if content:
                    for p_idx, page in enumerate(content):
                        for l_idx, line in enumerate(page):
                            for _, row in original_data.iterrows():
                                new_row = row.to_dict()
                                new_row.update({"page": p_idx, "line": l_idx, "line_data": line})
                                batch_rows.append(new_row)
                else:
                    # failed/timed out - keep a row anyway so nothing just disappears
                    for _, row in original_data.iterrows():
                        new_row = row.to_dict()
                        new_row.update({"page": None, "line": None, "line_data": None})
                        batch_rows.append(new_row)

            # write as we go, so a crash mid-run doesn't lose everything
            if batch_rows:
                pd.DataFrame(batch_rows).to_csv(
                    output_path,
                    mode="a",
                    index=False,
                    header=not os.path.exists(output_path),
                    encoding="utf-8-sig",
                )

            del batch_results, batch_rows
            gc.collect()

            done_count = min(i + batch_size, total_unique)
            progress_fn(done_count, total_unique)
            log_fn(f"Progress: {done_count}/{total_unique} saved to {os.path.basename(output_path)}")

        if not stop_event.is_set():
            log_fn("-" * 30)
            log_fn(f"Done. Output saved to: {output_path}")
        done_fn(success=not stop_event.is_set())

    except Exception as e:
        log_fn(f"Unexpected error: {e}")
        done_fn(success=False)
