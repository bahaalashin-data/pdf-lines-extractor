# PDF Text Extractor v2.0

A desktop tool that takes PDF URLs or local PDF paths from an Excel file,
extracts the text from every page, and writes it to a single, structured CSV -
one row per line, with the original Excel columns kept alongside it.

I built this to automate a repetitive data-extraction task I was doing by
hand: pulling text out of thousands of PDFs and getting it into a flat,
analyzable format. It started as a Jupyter notebook script and I later
wrapped it in a GUI so it's easier to run without touching code each time.


![Completed extraction with progress, status, and log](docs/final_dialog.png)

![Failed PDFs tab with per-file error details](docs/final_failed.png)


## Features

- Dark, point-and-click Tkinter GUI
- Clear progress, status, log, and failed-PDF panels
- Per-file timeout, so one slow or broken PDF doesn't stall the whole batch
- Optional retry with a longer timeout for slow PDFs
- Visual line grouping based on word positions, including rotated pages
- Detection of image-only PDFs that need OCR
- Batched CSV writing - results from completed batches remain saved if a run
  stops or is interrupted
- A separate `_failed.xlsx` report and live failed-PDF list
- Live progress, success/failure/timeout counts, and log panel
- Configurable timeout, retry timeout, and batch size from the UI

## How it works

```
Excel file (list of PDF URLs)
        |
        v
  for each batch of URLs:
        |
        v
  extract text, line by line, from each PDF
        |
        v
  append the results to the output CSV
```

PDFs are processed by a warmed worker process. If a PDF exceeds its timeout,
the worker is stopped and restarted; an optional longer retry is attempted
before the file is marked as failed. Extracted words are grouped into visual
lines using their page positions. Image-only PDFs are reported as requiring
OCR; OCR itself is not performed.

## Requirements

- Python 3.9+
- The included `Customs.py` module for reading local and HTTP(S) PDFs

Install the Python dependencies:

```bash
py -m pip install -r requirements.txt
```

Use `python -m pip` instead of `py -m pip` if that is your Windows Python
launcher.

### About the `Customs` module

[`Customs.py`](Customs.py) provides the PDF source helpers used by the core:
`Get_local_pdf(path)` reads a local PDF and `Get_URL_PDF(url)` downloads an
HTTP(S) PDF. Both return the raw bytes; PyMuPDF opens and extracts the document
in the worker process.

Install `xlrd` as well as `openpyxl` to enable both `.xls` and `.xlsx` input.

## Usage

1. Run the app:

   ```bash
   py gui.py
   ```

   On systems where `py` is not available, use `python gui.py` instead.

2. Pick your input Excel file. It needs a `PDF_URL` column containing PDF
    URLs or local PDF paths. PDF URLs must end in `.pdf` (for example
    `https://arxiv.org/pdf/1706.03762.pdf`). If your column has a different
    name, change the `PDF_URL_COLUMN` constant in `gui.py`. Any other columns
    are carried through to the output. The column names `page`, `line`, and
    `line_data` are reserved for extraction results and must not be used by the
    input workbook.

3. Pick where you want the output CSV saved. By default, selecting an input
   file creates an `<input-name>_output.csv` in the same folder as the input.

4. Adjust the timeout, retry timeout, and batch size if needed.

5. Hit **Start**. You can hit **Stop** at any point; the current file finishes,
   the results of every file processed so far are saved, and the run stops.

The CSV keeps the original Excel columns and has one row per extracted line.
Each distinct PDF URL is processed once; if the URL appears multiple times,
the first matching Excel row supplies the columns in the CSV. PDFs that fail
are recorded in `<output-name>_failed.xlsx` with the reason and are omitted
from the CSV.

### Sample input

`sample_input.xlsx` is included so you can try the tool immediately without
needing your own data. It points to a handful of well-known, publicly
available papers on [arXiv](https://arxiv.org) - stable links, no auth
required, safe to share.

## Design decisions

A couple of the default settings look arbitrary at first glance, so here's
the reasoning:

**Timeout per file: 5 seconds.** This was tuned against an internal source
where PDFs load quickly and reliably (roughly 1000 PDFs per 50 seconds in
practice). If you're pointing this at PDFs on the open internet instead
(like the sample file above), external servers are slower and less
predictable - bump this up to 20-30 seconds or you'll see files fail with a
timeout that would've succeeded given more time. Note that downloads are also
capped at 30 seconds inside `Customs.py` (`_DOWNLOAD_TIMEOUT`); if your server
is slower than that, raise this constant as well.

**Retry timeout: 20 seconds.** A file that reaches the initial timeout is
retried once with this longer timeout. Set it to `0` to disable retries.

**Batch size: 100.** This is a balance between three things:
- *data safety* - smaller batches mean less is lost if the process gets
  killed mid-run, since we write to CSV after every batch
- *I/O overhead* - too small, and you're opening/writing the file constantly
- *memory* - each batch is garbage-collected (`gc.collect()`) once it's
  written, so 100 keeps memory use predictable even on a run of 50,000+ PDFs

The timeout, retry timeout, and batch size are all exposed in the UI, so
there's no need to touch the code to change them for a different workload.

## Project structure

```
pdf-lines-extractor/
├── Customs.py          # reads PDFs from local paths and HTTP(S) URLs
├── core.py             # extraction, batching, and CSV-writing logic
├── gui.py              # Tkinter interface
├── requirements.txt
├── sample_input.xlsx   # sample input workbook
├── portfolio.json
├── .gitignore
├── LICENSE
├── README.md
└── docs/               # application screenshots
    ├── final_dialog.png
    └── final_failed.png
```

`core.py` and `gui.py` are kept separate on purpose - the extraction logic
doesn't know or care that it's being driven by a GUI, which makes it easier
to read, test, or reuse (e.g. from a command-line script) later.

## Building a standalone .exe (optional)

If you want to hand this to someone without Python installed:

```bash
py -m pip install pyinstaller
py -m PyInstaller --onefile --windowed gui.py
```

The `.exe` will show up in `dist/`. It's not checked into this repo (binary
files don't belong in source control) - if you want to distribute one,
attach it to a [GitHub Release](https://docs.github.com/en/repositories/releasing-projects-on-github)
instead of committing it.


## License

MIT - see [LICENSE](LICENSE).


---
Developed by BaHaa Lasheen

Documentation drafted with AI assistance, reviewed and refined by me.

