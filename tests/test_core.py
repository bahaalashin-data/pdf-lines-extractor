import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import core


class ReservedOutputColumnsTests(unittest.TestCase):
    def test_reserved_columns_fail_before_existing_outputs_are_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "input.xlsx"
            output_path = Path(directory) / "output.csv"
            failed_path = Path(directory) / "output_failed.xlsx"
            input_path.touch()
            output_path.write_text("existing csv", encoding="utf-8")
            failed_path.write_text("existing report", encoding="utf-8")

            params = {
                "input_path": str(input_path),
                "output_path": str(output_path),
                "url_column": "PDF_URL",
                "timeout": 5,
                "retry_timeout": 20,
                "batch_size": 100,
            }
            log_messages = []
            completion = []
            input_frame = pd.DataFrame(
                {"PDF_URL": ["https://example.com/a.pdf"], "line_data": ["source"]}
            )

            with patch("pandas.read_excel", return_value=input_frame):
                core.run_extraction(
                    params,
                    threading.Event(),
                    log_messages.append,
                    lambda *_: None,
                    lambda success: completion.append(success),
                )

            self.assertEqual(completion, [False])
            self.assertIn("reserved output columns: line_data", log_messages[-1])
            self.assertEqual(output_path.read_text(encoding="utf-8"), "existing csv")
            self.assertEqual(failed_path.read_text(encoding="utf-8"), "existing report")


if __name__ == "__main__":
    unittest.main()
