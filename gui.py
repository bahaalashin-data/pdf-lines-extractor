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

COLORS = {
    "background": "#111827",
    "surface": "#1f2937",
    "surface_alt": "#374151",
    "border": "#4b5563",
    "text": "#f9fafb",
    "muted": "#cbd5e1",
    "primary": "#60a5fa",
    "primary_dark": "#3b82f6",
    "success": "#4ade80",
    "danger": "#fb7185",
    "warning": "#fbbf24",
}


class ExtractorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Text Extractor v2.0")
        self.geometry("900x900")
        self.minsize(900, 860)
        self.configure(bg=COLORS["background"])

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

        self._configure_style()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._poll)

    def _configure_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(
            ".",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("Segoe UI", 11),
        )
        style.configure("TFrame", background=COLORS["background"])
        style.configure(
            "Card.TFrame",
            background=COLORS["surface"],
            bordercolor=COLORS["border"],
        )
        style.configure(
            "TLabel",
            background=COLORS["background"],
            foreground=COLORS["text"],
            font=("Segoe UI", 11),
        )
        style.configure(
            "HeaderTitle.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            font=("Segoe UI", 20, "bold"),
        )
        style.configure(
            "HeaderSubtitle.TLabel",
            background=COLORS["surface"],
            foreground=COLORS["muted"],
            font=("Segoe UI", 11),
        )
        style.configure(
            "TLabelframe",
            background=COLORS["surface"],
            bordercolor=COLORS["border"],
            borderwidth=1,
            relief="solid",
        )
        style.configure(
            "TLabelframe.Label",
            background=COLORS["surface"],
            foreground=COLORS["primary"],
            font=("Segoe UI", 12, "bold"),
        )
        style.configure(
            "TEntry",
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            lightcolor=COLORS["border"],
            darkcolor=COLORS["border"],
            padding=(10, 8),
        )
        style.configure(
            "TSpinbox",
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            arrowcolor=COLORS["muted"],
            padding=(8, 7),
        )
        style.configure(
            "TButton",
            background=COLORS["surface_alt"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            lightcolor=COLORS["surface"],
            darkcolor=COLORS["border"],
            font=("Segoe UI", 11, "bold"),
            padding=(16, 10),
        )
        style.map(
            "TButton",
            background=[("active", "#4b5563"), ("pressed", "#374151")],
            foreground=[("disabled", COLORS["muted"])],
        )
        style.configure(
            "Primary.TButton",
            background=COLORS["primary"],
            foreground="#ffffff",
            bordercolor=COLORS["primary"],
        )
        style.map(
            "Primary.TButton",
            background=[
                ("active", COLORS["primary_dark"]),
                ("pressed", "#2563eb"),
                ("disabled", "#64748b"),
            ],
            foreground=[("disabled", "#cbd5e1")],
        )
        style.configure(
            "Danger.TButton",
            background="#4a1d28",
            foreground=COLORS["danger"],
            bordercolor="#881337",
        )
        style.map(
            "Danger.TButton",
            background=[
                ("active", "#701a32"),
                ("pressed", "#881337"),
                ("disabled", "#374151"),
            ],
            foreground=[("disabled", "#94a3b8")],
        )
        style.configure(
            "Horizontal.TProgressbar",
            troughcolor=COLORS["surface_alt"],
            background=COLORS["primary"],
            bordercolor=COLORS["border"],
            lightcolor=COLORS["primary"],
            darkcolor=COLORS["primary"],
        )
        style.configure(
            "TNotebook",
            background=COLORS["background"],
            borderwidth=0,
        )
        style.configure(
            "TNotebook.Tab",
            background=COLORS["surface_alt"],
            foreground=COLORS["muted"],
            padding=(18, 10),
            font=("Segoe UI", 11, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[
                ("selected", COLORS["surface"]),
                ("active", "#4b5563"),
            ],
            foreground=[
                ("selected", COLORS["primary"]),
                ("active", COLORS["text"]),
            ],
        )
        style.configure(
            "Treeview",
            background=COLORS["surface"],
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            rowheight=32,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Treeview.Heading",
            background=COLORS["surface_alt"],
            foreground=COLORS["text"],
            bordercolor=COLORS["border"],
            font=("Segoe UI", 10, "bold"),
            padding=(8, 6),
        )
        style.map(
            "Treeview",
            background=[("selected", "#dbeafe")],
            foreground=[("selected", COLORS["text"])],
        )

    def _build(self):
        pad = {"padx": 10, "pady": 5}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)

        header = ttk.Frame(self, style="Card.TFrame", padding=(18, 14))
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        ttk.Label(
            header,
            text="PDF Text Extractor v2.0",
            style="HeaderTitle.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            header,
            text="Extract text from PDFs into a structured CSV file",
            style="HeaderSubtitle.TLabel",
        ).pack(anchor="w", pady=(2, 0))

        settings = ttk.LabelFrame(self, text="Settings")
        settings.grid(row=1, column=0, sticky="ew", padx=10, pady=10)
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
            foreground=COLORS["muted"],
        ).grid(row=1, column=0, columnspan=3, sticky="w", padx=10)

        ttk.Label(settings, text="Output CSV (default: same folder):").grid(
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
        buttons.grid(row=2, column=0, sticky="ew", padx=10)
        self.btn_start = ttk.Button(
            buttons, text="Start", command=self._start, style="Primary.TButton"
        )
        self.btn_start.pack(side="left")
        self.btn_stop = ttk.Button(
            buttons,
            text="Stop",
            command=self._stop,
            state="disabled",
            style="Danger.TButton",
        )
        self.btn_stop.pack(side="left", padx=8)

        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.grid(row=3, column=0, sticky="ew", padx=10, pady=(12, 2))
        self.lbl_stats = ttk.Label(
            self,
            text="Ready.",
            font=("Segoe UI", 11, "bold"),
            foreground=COLORS["muted"],
        )
        self.lbl_stats.grid(row=4, column=0, sticky="w", padx=10)

        self.footer = ttk.Label(
            self,
            text="Developed by BaHaa",
            cursor="hand2",
            foreground=COLORS["muted"],
            font=("Segoe UI", 10, "bold"),
        )
        self.footer.grid(row=6, column=0, sticky="e", padx=12, pady=(4, 10))
        self.footer.bind(
            "<Enter>",
            lambda _event: self.footer.configure(foreground=COLORS["primary"]),
        )
        self.footer.bind(
            "<Leave>",
            lambda _event: self.footer.configure(foreground=COLORS["muted"]),
        )

        self.tabs = ttk.Notebook(self)
        self.tabs.grid(row=5, column=0, sticky="nsew", padx=10, pady=10)

        log_frame = ttk.Frame(self.tabs)
        self.tabs.add(log_frame, text="Log")
        self.txt = tk.Text(
            log_frame,
            height=18,
            state="disabled",
            wrap="word",
            bg=COLORS["surface"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="flat",
            padx=12,
            pady=10,
            font=("Segoe UI", 10),
        )
        self.txt.tag_configure("error", foreground=COLORS["danger"])
        self.txt.tag_configure("warning", foreground=COLORS["warning"])
        self.txt.tag_configure("success", foreground=COLORS["success"])
        self.txt.tag_configure("normal", foreground=COLORS["text"])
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
        self.failures.tag_configure("alternate", background="#263445")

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
            done, total, ok, failed, timeouts = stats
            summary = f"{done}/{total}   |   Done: {ok}   Failed: {failed}"
            if timeouts:
                summary += f"   (Timeouts: {timeouts})"
            if not success:
                summary = f"{status}   |   {summary}"
            self.lbl_stats.configure(text=summary)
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
            content,
            text=status,
            font=("Segoe UI", 12, "bold"),
            foreground=(
                COLORS["success"]
                if status.startswith(("Done", "Stopped"))
                else COLORS["primary"]
            ),
        ).pack(anchor="w", pady=(0, 12))
        ttk.Button(
            content,
            text="OK",
            command=dialog.destroy,
            style="Primary.TButton",
        ).pack(anchor="e")
        dialog.update_idletasks()
        dialog.geometry(f"360x{dialog.winfo_reqheight()}")
        dialog.grab_set()
        dialog.focus_set()

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.txt.configure(state="normal")
                    if payload.startswith(("ERROR:", "Failed")):
                        tag = "error"
                    elif payload.startswith(("Warning:", "Stopping")):
                        tag = "warning"
                    elif payload.startswith(("Done", "Progress:")):
                        tag = "success"
                    else:
                        tag = "normal"
                    self.txt.insert("end", payload + "\n", tag)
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
                            f"{done}/{total}   |   Done: {ok}   "
                            f"Failed: {failed}"
                            + (f"   (Timeouts: {timeouts})" if timeouts else "")
                        ),
                        foreground=(
                            COLORS["warning"]
                            if failed or timeouts
                            else COLORS["success"]
                        ),
                    )
                elif kind == "failure":
                    source, comment = payload
                    row_count = len(self.failures.get_children())
                    tags = ("alternate",) if row_count % 2 else ()
                    self.failures.insert(
                        "",
                        "end",
                        values=(source, comment),
                        tags=tags,
                    )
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
