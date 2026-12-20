"""Tkinter interface for the PDF text extractor."""

import os
import queue
import socket
import threading
import multiprocessing
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import run_extraction, shutdown_worker

LOCK_PORT = 48653
PDF_URL_COLUMN = "PDF_URL"


class ExtractorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Text Extractor")
        self.geometry("720x700")
        self.minsize(640, 700)

        self.q = queue.Queue()
        self.stop_event = threading.Event()
        self.worker_thread = None
        self.closing = False
        self.last_error = None
        self.last_stats = None

        self.var_input = tk.StringVar()
        self.var_output = tk.StringVar()
        self.var_timeout = tk.IntVar(value=5)
        self.var_retry = tk.IntVar(value=20)
        self.var_batch = tk.IntVar(value=100)

        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)

    def _build(self):
        pad = {"padx": 10, "pady": 5}
        settings = ttk.LabelFrame(self, text="Settings")
        settings.pack(fill="x", padx=10, pady=10)
        settings.columnconfigure(1, weight=1)

        ttk.Label(settings, text="Input Excel:").grid(
            row=0, column=0, sticky="w", **pad
        )
        ttk.Entry(settings, textvariable=self.var_input).grid(
            row=0, column=1, sticky="ew", **pad
        )
        ttk.Button(settings, text="Browse", command=self._pick_input).grid(
            row=0, column=2, **pad
        )
        ttk.Label(
            settings,
            text="Input: Excel file (.xlsx or .xls) with a PDF_URL column.",
            wraplength=560,
        ).grid(row=1, column=0, columnspan=3, sticky="w", padx=10)

        ttk.Label(settings, text="Output CSV:").grid(
            row=2, column=0, sticky="w", **pad
        )
        ttk.Entry(settings, textvariable=self.var_output).grid(
            row=2, column=1, sticky="ew", **pad
        )
        ttk.Button(settings, text="Browse", command=self._pick_output).grid(
            row=2, column=2, **pad
        )

        ttk.Label(settings, text="Timeout per file (sec):").grid(
            row=3, column=0, sticky="w", **pad
        )
        ttk.Spinbox(
            settings, from_=1, to=600, textvariable=self.var_timeout, width=8
        ).grid(row=3, column=1, sticky="w", **pad)

        ttk.Label(settings, text="Retry timeout (sec, 0 = off):").grid(
            row=4, column=0, sticky="w", **pad
        )
        ttk.Spinbox(
            settings, from_=0, to=1200, textvariable=self.var_retry, width=8
        ).grid(row=4, column=1, sticky="w", **pad)

        ttk.Label(settings, text="Batch size (save every N):").grid(
            row=5, column=0, sticky="w", **pad
        )
        ttk.Spinbox(
            settings, from_=1, to=5000, textvariable=self.var_batch, width=8
        ).grid(row=5, column=1, sticky="w", **pad)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=10)
        self.btn_start = ttk.Button(buttons, text="Start", command=self._start)
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(
            buttons, text="Stop", command=self._stop, state="disabled"
        )
        self.btn_stop.pack(side="left", padx=8)

        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.pack(fill="x", padx=10, pady=(12, 2))
        self.lbl_stats = ttk.Label(self, text="Ready.")
        self.lbl_stats.pack(anchor="w", padx=10)

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=10)

        log_frame = ttk.Frame(self.tabs)
        self.tabs.add(log_frame, text="Log")
        self.txt = tk.Text(log_frame, height=10, state="disabled", wrap="word")
        log_scroll = ttk.Scrollbar(log_frame, command=self.txt.yview)
        self.txt.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right", fill="y")
        self.txt.pack(fill="both", expand=True)

        failures_frame = ttk.Frame(self.tabs)
        self.tabs.add(failures_frame, text="Failed PDFs")
        self.failures = ttk.Treeview(
            failures_frame, columns=("pdf", "comment"), show="headings"
        )
        self.failures.heading("pdf", text="PDF")
        self.failures.heading("comment", text="Comment")
        self.failures.column("pdf", width=300)
        self.failures.column("comment", width=360)
        failures_scroll = ttk.Scrollbar(
            failures_frame, command=self.failures.yview
        )
        failures_horizontal = ttk.Scrollbar(
            failures_frame, orient="horizontal", command=self.failures.xview
        )
        self.failures.configure(
            yscrollcommand=failures_scroll.set,
            xscrollcommand=failures_horizontal.set,
        )
        failures_scroll.pack(side="right", fill="y")
        failures_horizontal.pack(side="bottom", fill="x")
        self.failures.pack(fill="both", expand=True)

        self.footer = ttk.Label(self, text="Developed by BaHaa", cursor="hand2")
        self.footer.pack(anchor="e", padx=12, pady=(0, 8))
        self.footer.bind(
            "<Enter>", lambda _event: self.footer.configure(foreground="#1769aa")
        )
        self.footer.bind(
            "<Leave>", lambda _event: self.footer.configure(foreground="")
        )

    def _pick_input(self):
        path = filedialog.askopenfilename(
            filetypes=[
                ("Excel files", "*.xlsx *.xls"),
                ("All files", "*.*"),
            ]
        )
        if path:
            self.var_input.set(path)
            if not self.var_output.get():
                self.var_output.set(os.path.splitext(path)[0] + "_output.csv")

    def _pick_output(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if path:
            self.var_output.set(path)

    def _log(self, text):
        if text.startswith("ERROR:"):
            self.last_error = text[len("ERROR:"):].strip()
        self.q.put(("log", text))

    def _set_running(self, running):
        self.btn_start.configure(state="disabled" if running else "normal")
        self.btn_stop.configure(state="normal" if running else "disabled")

    def _start(self):
        if self.worker_thread and self.worker_thread.is_alive():
            return

        input_path = self.var_input.get().strip()
        output_path = self.var_output.get().strip()
        if not input_path or not os.path.exists(input_path):
            messagebox.showerror("Error", "Input file not found.")
            return
        if os.path.splitext(input_path)[1].lower() not in (".xlsx", ".xls"):
            messagebox.showerror(
                "Error", "Input must be an Excel file (.xlsx or .xls)."
            )
            return
        if not output_path:
            messagebox.showerror("Error", "Please choose an output CSV path.")
            return
        if os.path.splitext(output_path)[1].lower() != ".csv":
            messagebox.showerror("Error", "Output must be a CSV file (.csv).")
            return

        failed_output = os.path.splitext(output_path)[0] + "_failed.xlsx"
        input_abs = os.path.normcase(os.path.abspath(input_path))
        if input_abs in {
            os.path.normcase(os.path.abspath(output_path)),
            os.path.normcase(os.path.abspath(failed_output)),
        }:
            messagebox.showerror("Error", "Input and output files must be different.")
            return

        try:
            params = {
                "input_path": input_path,
                "output_path": output_path,
                "url_column": PDF_URL_COLUMN,
                "timeout": int(self.var_timeout.get()),
                "retry_timeout": int(self.var_retry.get()),
                "batch_size": int(self.var_batch.get()),
            }
        except (tk.TclError, ValueError):
            messagebox.showerror(
                "Error", "Timeout, retry timeout, and batch size must be numbers."
            )
            return
        if (
            params["timeout"] < 1
            or params["retry_timeout"] < 0
            or params["batch_size"] < 1
        ):
            messagebox.showerror(
                "Error",
                "Timeout must be at least 1, retry timeout cannot be negative, "
                "and batch size must be at least 1.",
            )
            return

        self.stop_event.clear()
        self.last_error = None
        self.last_stats = None
        for item in self.failures.get_children():
            self.failures.delete(item)
        self._clear_log()
        self._set_running(True)
        self.progress["value"] = 0
        self.lbl_stats.configure(text="Starting...")
        self.worker_thread = threading.Thread(
            target=run_extraction,
            args=(
                params,
                self.stop_event,
                self._log,
                self._update_progress,
                self._on_done,
                self._add_failure,
                self._update_stats,
            ),
            daemon=True,
        )
        self.worker_thread.start()

    def _stop(self):
        self.stop_event.set()
        self.btn_stop.configure(state="disabled")
        self._log("Stopping after the current file...")

    def _on_close(self):
        self.closing = True
        self.stop_event.set()
        try:
            shutdown_worker()
        finally:
            self.destroy()

    def _add_failure(self, source, comment):
        self.q.put(("failure", (source, comment)))

    def _update_progress(self, done, total):
        self.q.put(("progress", (done, total)))

    def _update_stats(self, done, total, ok, failed, timeouts):
        self.q.put(("stats", (done, total, ok, failed, timeouts)))

    def _on_done(self, success):
        self.q.put(("done", success))

    def _finish(self, success):
        self._set_running(False)
        stats = self.last_stats
        if success:
            status = "Done!"
        elif self.stop_event.is_set():
            status = f"Stopped. {stats[0]}/{stats[1]} processed." if stats else "Stopped."
        else:
            messagebox.showerror(
                "Error",
                self.last_error or "Extraction failed. Check the log for details.",
            )
            self.lbl_stats.configure(text="Finished with errors; see the log.")
            return

        if stats:
            _done, _total, ok, failed, timeouts = stats
            counts = f"OK: {ok}   Failed: {failed}   (Timeouts: {timeouts})"
            self.lbl_stats.configure(text=f"{status}   |   {counts}")
        else:
            self.lbl_stats.configure(text=status)
        self._show_completion_dialog(status)

    def _show_completion_dialog(self, status):
        dialog = tk.Toplevel(self)
        dialog.title("Finished")
        dialog.transient(self)
        dialog.resizable(False, False)

        content = ttk.Frame(dialog, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(
            content, text=status, font=("TkDefaultFont", 10, "bold")
        ).pack(anchor="w", pady=(0, 12))
        ttk.Button(content, text="OK", command=dialog.destroy).pack(anchor="e")
        dialog.update_idletasks()
        dialog.geometry(f"320x{dialog.winfo_reqheight()}")
        dialog.grab_set()
        dialog.focus_set()

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.txt.configure(state="normal")
                    self.txt.insert("end", payload + "\n")
                    self.txt.see("end")
                    self.txt.configure(state="disabled")
                elif kind == "progress":
                    done, total = payload
                    self.progress["maximum"] = max(total, 1)
                    self.progress["value"] = done
                elif kind == "stats":
                    self.last_stats = payload
                    done, total, ok, failed, timeouts = payload
                    self.progress["maximum"] = max(total, 1)
                    self.progress["value"] = done
                    self.lbl_stats.configure(
                        text=(
                            f"{done}/{total}   |   OK: {ok}   "
                            f"Failed: {failed}   (Timeouts: {timeouts})"
                        )
                    )
                elif kind == "failure":
                    source, comment = payload
                    self.failures.insert("", "end", values=(source, comment))
                elif kind == "done":
                    self._finish(payload)
        except queue.Empty:
            pass
        if not self.closing:
            self.after(100, self._poll)

    def _clear_log(self):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")


def main():
    multiprocessing.freeze_support()
    if multiprocessing.parent_process() is not None:
        return

    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        lock.close()
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning("Already running", "PDF Text Extractor is already open.")
        root.destroy()
        return

    try:
        ExtractorApp().mainloop()
    finally:
        lock.close()
        shutdown_worker()


if __name__ == "__main__":
    main()
