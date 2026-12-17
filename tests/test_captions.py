"""Exercise the caption, include and table-order pins without a full guard run."""

import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TABLES = REPO / "paper/tables"
sys.path.insert(0, str(REPO / "scripts"))
try:
    from captions import CAPTIONS, check_captions
finally:
    sys.path.pop(0)


class CaptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paper = (REPO / "paper/index.qmd").read_text()
        cls.sections = {
            key: " ".join(body.split())
            for key, body in re.findall(r"^#+ .*?\{#sec-([\w-]+)[^}]*\}\n([\s\S]*?)(?=^#+ |\Z)", paper, re.M)
        }

    def failures(self, sections, tables=TABLES):
        results = check_captions(sections, tables)
        self.assertEqual(len(results), 7)
        return [label.split()[0] for label, ok in results if not ok]

    def test_published_captions_and_tables(self):
        self.assertEqual(self.failures(self.sections), [])

    def test_each_caption_belongs_to_its_table_in_its_section(self):
        mutations = {
            "documented": "any public source",
            "main": "the mean of five implicates",
            "published-run": "first under the published definitions and then in the main run",
            "alternatives": "less the main run's",
            "terms": "0.2 × FCSUti",
            "path": "percent of the stage before",
            "standard-errors": "without and with",
        }
        self.assertEqual(set(mutations), set(CAPTIONS))
        for key, phrase in mutations.items():
            tag, name, caption = CAPTIONS[key]
            self.assertIn(phrase, caption)
            for part in (phrase, name, "#tbl-" + tag):
                with self.subTest(section=key, part=part):
                    body = self.sections[key].replace(part, "[changed]")
                    # The original caption elsewhere in the section cannot satisfy the pin.
                    changed = {**self.sections, key: body + " " + caption}
                    self.assertEqual(self.failures(changed), ["tbl-" + tag])

    def test_revised_captions_reject_reversed_comparisons_and_treatments(self):
        for key, old, wrong in (
            ("documented", "each tested alternative", "each alternative"),
            ("documented", "which omits some", "which includes all"),
            ("alternatives", "its thresholds exceed BLS's", "its thresholds trail BLS's"),
            ("path", "our thresholds exceed BLS's", "our thresholds trail BLS's"),
            ("standard-errors", "our standard error with the benefits", "our standard error without the benefits"),
        ):
            with self.subTest(section=key, old=old):
                tag, _, caption = CAPTIONS[key]
                self.assertIn(old, caption)
                changed = self.sections[key].replace(caption, caption.replace(old, wrong))
                self.assertEqual(self.failures({**self.sections, key: changed}), ["tbl-" + tag])

    def test_each_caption_checks_table_columns_and_row_order(self):
        with tempfile.TemporaryDirectory() as directory:
            tables = Path(directory)
            for _, name, _ in CAPTIONS.values():
                shutil.copyfile(TABLES / name, tables / name)
            for tag, name, _ in CAPTIONS.values():
                lines = (TABLES / name).read_text().splitlines(keepends=True)
                for part in ("header", "rows"):
                    with self.subTest(table=name, part=part):
                        changed = lines.copy()
                        if part == "header":
                            changed[0] = changed[0].replace("| ", "| changed ", 1)
                        else:
                            changed[2], changed[3] = changed[3], changed[2]
                        (tables / name).write_text("".join(changed))
                        self.assertEqual(self.failures(self.sections, tables), ["tbl-" + tag])
                (tables / name).write_text("".join(lines))
