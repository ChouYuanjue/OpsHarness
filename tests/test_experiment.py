# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

import contextlib

import gzip

import io

import json

import tempfile

import unittest

from pathlib import Path

class ProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.keys = ["q0000", "q0001", "q0002"]
        for key, values in zip(self.keys, ([1, 2], [], [6, 8]), strict=True):
            with gzip.open(self.folder / (key + ".json.gz"), "wt") as f:
                json.dump({"samples": values}, f)
        (self.folder / "manifest.json").write_text(json.dumps({"queries": self.keys}))
        (self.folder / "private.json.gz").write_bytes(b"must not read")

    def paired(self):
        def side(hit, *events):
            return dict(
                route="top1" if hit else "recall",
                first_fields=dict(time=hit),
                predictions=["private-answer"],
                steps=[dict(streams=["traces"], event=e, error=e < 0) for e in events],
            )

        rows = [
            (1, side(True, 6), side(False, -2)),
            (2, side(False), side(True, 7)),
            (3, side(True, 9), side(True, 10)),
        ]
        return dict(
            queries=[
                dict(query=q, group=group, baseline=a, candidate=b, truth="private-truth")
                for q, (group, a, b) in zip(self.keys, rows, strict=True)
            ]
        )

    def test_contrast_runs_after_measuring_all_sources_and_retains_negative_controls(self):
        from evolve.experiment import contrast, parse, run

        index = self.folder / "index.json"
        index.write_text(json.dumps(self.paired()))
        result = io.StringIO()
        with contextlib.redirect_stdout(result):
            rows = run(lambda d: dict(fired=sum(d["samples"]) == 3), self.folder)
            profile = contrast(rows, "fired", "traces", index)
            print(profile)
        self.assertEqual(parse(result.getvalue(), self.keys), rows)
        self.assertNotIn("private-", str(profile))
        self.assertEqual(profile["sides"], ["baseline", "candidate"])
        a, b, c = profile["cases"]
        self.assertEqual(
            (a["outcome"], a["before"], a["after"], a["fields"]), ("loss", [6], [], ["time"])
        )
        self.assertEqual((b["outcome"], b["signal"], b["after"]), ("gain", "absent", [7]))
        self.assertEqual((c["outcome"], c["signal"]), ("held", "absent"))
        self.assertEqual(sum(d["incidents"] for d in profile["counts"]), 3)

    def test_contrast_handles_originals_repeated_questions_and_unscored_pairs(self):
        from evolve.experiment import contrast

        data = self.paired()
        for row in data["queries"]:
            row["original"] = row.pop("candidate")
        data["queries"][1]["group"] = 1
        data["queries"][2]["original"]["route"] = "invalid_output"
        path = self.folder / "index.json"
        path.write_text(json.dumps(data))
        rows = {q: dict(n=n) for q, n in zip(self.keys, [1, 2, None], strict=True)}
        profile = contrast(rows, "n", "traces", path)
        self.assertEqual(profile["sides"], ["original", "baseline"])
        self.assertEqual(profile["cases"][0]["outcome"], "gain")
        self.assertEqual(profile["cases"][2]["signal"], "unknown")
        self.assertEqual({r["outcome"] for r in profile["counts"]}, {"mixed", "invalid_output"})
        data["queries"][1].update(data["queries"][0], query=self.keys[1])
        data["queries"][2]["original"]["route"] = "multi"
        path.write_text(json.dumps(data))
        profile = contrast(rows, "n", "traces", path)
        self.assertEqual({r["outcome"] for r in profile["counts"]}, {"gain", "multi"})
        self.assertEqual(sum(r["incidents"] for r in profile["counts"]), 2)

    def test_contrast_refuses_unaligned_or_ambiguous_measurements(self):
        from evolve.experiment import contrast

        path = self.folder / "index.json"
        path.write_text(json.dumps(self.paired()))
        rows = {q: dict(n=1) for q in self.keys}
        for value in (-1, 1.2, "hit"):
            with self.assertRaises(ValueError):
                contrast(dict(rows, q0000=dict(n=value)), "n", "traces", path)
        for field, stream in (("missing", "traces"), ("n", "wrong")):
            with self.assertRaises(ValueError):
                contrast(rows, field, stream, path)
        with self.assertRaises(ValueError):
            contrast(dict(reversed(list(rows.items()))), "n", "traces", path)
        data = self.paired()
        data["queries"][1]["original"] = data["queries"][1]["candidate"]
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            contrast(rows, "n", "traces", path)

    def test_callback_sees_one_table_at_a_time_including_empty_controls(self):
        from evolve.experiment import parse, run

        seen = []

        def measure(data):
            self.assertEqual(set(data), {"samples"})
            values = data["samples"]
            seen.append(values)
            return {"n": len(values), "peak": max(values, default=None)}

        result = io.StringIO()
        with contextlib.redirect_stdout(result):
            run(measure, self.folder)
        text = result.getvalue()
        rows = parse(text, self.keys)
        self.assertEqual(len(seen), 3)
        self.assertEqual(rows["q0001"], {"n": 0, "peak": None})
        self.assertEqual(rows["q0002"]["peak"], 8)
        for malformed in (text.replace("q0001", "q0003"), text + text, text[:-4]):
            with self.assertRaises(ValueError):
                parse(malformed, self.keys)

    def test_reject_identifiers_bad_numbers_and_tables_outside_scope(self):
        from evolve.experiment import run

        for result in ({}, {"n": float("nan")}, {"label": "example"}, {"n": [1, 2]}):
            with self.assertRaises(ValueError):
                run(lambda d, item=result: item, self.folder)
        for invalid in (["q0000", "q0000"], ["../private"], ["q0001"], []):
            (self.folder / "manifest.json").write_text(json.dumps({"queries": invalid}))
            with self.assertRaises(ValueError):
                run(lambda d: {"count": 1}, self.folder)
