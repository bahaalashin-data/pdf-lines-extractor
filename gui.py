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
    "background": "#0e1420",
    "surface": "#161e2e",
    "surface_alt": "#222d42",
    "field": "#0b111b",
    "row_alt": "#111a28",
    "border": "#2c3a52",
    "text": "#e6edf7",
    "muted": "#93a3bd",
    "primary": "#4f8cff",
    "primary_hover": "#6ba0ff",
    "primary_dark": "#3a6fd8",
    "selection": "#1f3a66",
    "success": "#34d399",
    "danger": "#f87171",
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

        c = COLORS
        ui = ("Segoe UI", 10)
        ui_bold = ("Segoe UI", 10, "bold")

        # Defaults for every widget: dark, flat, no white bevels.
        style.configure(
            ".",
            background=c["background"],
            foreground=c["text"],
            font=ui,
            bordercolor=c["border"],
            lightcolor=c["border"],
            darkcolor=c["border"],
            troughcolor=c["field"],
            focuscolor=c["background"],
            selectbackground=c["selection"],
            selectforeground=c["text"],
            insertcolor=c["text"],
        )
        style.configure("TFrame", background=c["background"])
        style.configure("Card.TFrame", background=c["surface"], bordercolor=c["border"])
        style.configure("TLabel", background=c["background"], foreground=c["text"], font=ui)
        style.configure("Card.TLabel", background=c["surface"], foreground=c["text"], font=ui)
        style.configure(
            "HeaderTitle.TLabel",
            background=c["surface"],
            foreground=c["text"],
            font=("Segoe UI", 20, "bold"),
        )
        style.configure(
            "HeaderSubtitle.TLabel",
            background=c["surface"],
            foreground=c["muted"],
            font=("Segoe UI", 11),
        )
        style.configure(
            "TLabelframe",
            background=c["surface"],
            bordercolor=c["border"],
            lightcolor=c["surface"],
            darkcolor=c["surface"],
            borderwidth=1,
            relief="solid",
        )
        style.configure(
            "TLabelframe.Label",
            background=c["background"],
            foreground=c["primary"],
            font=("Segoe UI", 11, "bold"),
        )

        # Inputs
        for name in ("TEntry", "TSpinbox"):
            style.configure(
                name,
                fieldbackground=c["field"],
                foreground=c["text"],
                bordercolor=c["border"],
                lightcolor=c["field"],
                darkcolor=c["field"],
                insertcolor=c["text"],
                padding=(8, 6),
            )
            style.map(
                name,
                bordercolor=[("focus", c["primary"])],
                lightcolor=[("focus", c["primary"])],
                darkcolor=[("focus", c["primary"])],
            )
        style.configure(
            "TSpinbox",
            background=c["surface_alt"],
            arrowcolor=c["muted"],
            arrowsize=14,
        )
        style.map("TSpinbox", background=[("active", c["border"])])

        # Buttons
        style.configure(
            "TButton",
            background=c["surface_alt"],
            foreground=c["text"],
            bordercolor=c["border"],
            lightcolor=c["surface_alt"],
            darkcolor=c["surface_alt"],
            font=ui_bold,
            padding=(18, 9),
        )
        style.map(
            "TButton",
            background=[("active", "#2d3b55"), ("pressed", "#1b2536")],
            foreground=[("disabled", c["muted"])],
        )
        style.configure(
            "Primary.TButton",
            background=c["primary"],
            foreground="#ffffff",
            bordercolor=c["primary"],
            lightcolor=c["primary"],
            darkcolor=c["primary"],
        )
        style.map(
            "Primary.TButton",
            background=[
                ("active", c["primary_hover"]),
                ("pressed", c["primary_dark"]),
                ("disabled", "#243252"),
            ],
            foreground=[("disabled", c["muted"])],
            bordercolor=[("disabled", "#243252")],
            lightcolor=[("disabled", "#243252")],
            darkcolor=[("disabled", "#243252")],
        )
        style.configure(
            "Danger.TButton",
            background="#3a1f29",
            foreground=c["danger"],
            bordercolor="#7f1d3a",
            lightcolor="#3a1f29",
            darkcolor="#3a1f29",
        )
        style.map(
            "Danger.TButton",
            background=[
                ("active", "#52263a"),
                ("pressed", "#7f1d3a"),
                ("disabled", c["surface_alt"]),
            ],
            foreground=[("disabled", c["muted"])],
            bordercolor=[("disabled", c["border"])],
            lightcolor=[("disabled", c["surface_alt"])],
            darkcolor=[("disabled", c["surface_alt"])],
        )

        # Progress bar
        style.configure(
            "Horizontal.TProgressbar",
            troughcolor=c["surface_alt"],
            background=c["primary"],
            bordercolor=c["surface_alt"],
            lightcolor=c["primary"],
            darkcolor=c["primary"],
            thickness=14,
        )

        # Scrollbars
        for name in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
            style.configure(
                name,
                background=c["surface_alt"],
                troughcolor=c["field"],
                bordercolor=c["field"],
                lightcolor=c["surface_alt"],
                darkcolor=c["surface_alt"],
                arrowcolor=c["muted"],
                arrowsize=14,
            )
            style.map(name, background=[("active", c["border"]), ("pressed", c["border"])])

        # Tabs
        style.configure(
            "TNotebook",
            background=c["background"],
            borderwidth=0,
            bordercolor=c["border"],
            lightcolor=c["background"],
            darkcolor=c["background"],
            tabmargins=(0, 6, 0, 0),
        )
        style.configure(
            "TNotebook.Tab",
            background=c["surface"],
            foreground=c["muted"],
            bordercolor=c["border"],
            lightcolor=c["surface"],
            darkcolor=c["surface"],
            padding=(22, 9),
            font=ui_bold,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", c["field"]), ("active", c["surface_alt"])],
            foreground=[("selected", c["primary"]), ("active", c["text"])],
            lightcolor=[("selected", c["field"])],
            darkcolor=[("selected", c["field"])],
            padding=[("selected", (22, 9))],
            expand=[("selected", (0, 0, 0, 0))],
        )

        # Failed-PDF table
        style.configure(
            "Treeview",
            background=c["field"],
            fieldbackground=c["field"],
            foreground=c["text"],
            bordercolor=c["border"],
            lightcolor=c["field"],
            darkcolor=c["field"],
            rowheight=30,
            font=ui,
        )
        style.configure(
            "Treeview.Heading",
            background=c["surface_alt"],
            foreground=c["text"],
            bordercolor=c["border"],
            lightcolor=c["surface_alt"],
            darkcolor=c["surface_alt"],
            relief="flat",
            font=ui_bold,
            padding=(8, 7),
        )
        style.map("Treeview.Heading", background=[("active", "#2d3b55")])
        style.map(
            "Treeview",
            background=[("selected", c["selection"])],
            foreground=[("selected", c["text"])],
        )

    def _build(self):
        pad = {"padx": 12, "pady": 6}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)

        header = ttk.Frame(self, style="Card.TFrame", padding=(0, 0, 0, 14))
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        tk.Frame(header, height=3, bg=COLORS["primary"]).pack(fill="x", pady=(0, 12))
        ttk.Label(
            header,
            text="PDF Text Extractor v2.0",
            style="HeaderTitle.TLabel",
        ).pack(anchor="w", padx=20)
        ttk.Label(
            header,
            text="Extract text from PDFs into a structured CSV file",
            style="HeaderSubtitle.TLabel",
        ).pack(anchor="w", padx=20, pady=(2, 0))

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

        for child in settings.winfo_children():
            if isinstance(child, ttk.Label):
                child.configure(style="Card.TLabel")

        buttons = ttk.Frame(self)
        buttons.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 2))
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
            bg=COLORS["field"],
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            selectbackground=COLORS["selection"],
            selectforeground=COLORS["text"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=COLORS["border"],
            highlightcolor=COLORS["border"],
            padx=14,
            pady=12,
            font=("Consolas", 10),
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
        self.failures.tag_configure("alternate", background=COLORS["row_alt"])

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
        dialog.configure(bg=COLORS["background"])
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
                    lowered = payload.strip().lower()
                    if lowered.startswith(("error", "failed")):
                        tag = "error"
                    elif lowered.startswith(
                        ("warning", "stopping", "stopped", "timeout", "retrying")
                    ):
                        tag = "warning"
                    elif lowered.startswith(("done", "progress:", "recovered")):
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