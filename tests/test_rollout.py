# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

import unittest
from pathlib import Path

class Observability(unittest.TestCase):
    def test_codex_item_completed_is_a_turn_and_uses_model(self):
        import json
        import tempfile

        from observability import codex_backend as cb

        rows = [
            ("session_meta", {"model_provider": "openai"}),
            ("turn_context", {"model": "example-model"}),
            (
                "event_msg",
                {
                    "type": "item_completed",
                    "item": {
                        "type": "UserMessage",
                        "content": [{"type": "text", "text": "$diagnose demo"}],
                    },
                },
            ),
            (
                "response_item",
                {"type": "custom_tool_call", "name": "exec", "call_id": "c", "input": "read data"},
            ),
            (
                "response_item",
                {
                    "type": "custom_tool_call_output",
                    "call_id": "c",
                    "output": [{"type": "input_text", "text": "evidence"}],
                },
            ),
            (
                "response_item",
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "{}"}],
                },
            ),
        ]
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "session.jsonl"
            p.write_text(
                "".join(
                    json.dumps({"type": k, "payload": v, "timestamp": "2026-01-01T00:00:00Z"})
                    + "\n"
                    for k, v in rows
                )
            )
            (t,) = cb.extract_trajectories(p, "test", temp)
            self.assertEqual(t["model"], "example-model")
            self.assertEqual(t["stats"]["n_tool_calls"], 1)
            self.assertEqual(t["events"][1]["output"], "evidence")
            self.assertEqual(t["final_text"], "{}")

    def test_legacy_and_new_anchor_do_not_duplicate_turn(self):
        from observability import codex_backend as cb

        def event(payload):
            return {"type": "event_msg", "payload": payload}

        user = "$diagnose example"
        modern = event(
            {
                "type": "item_completed",
                "item": {"type": "UserMessage", "content": [{"type": "text", "text": user}]},
            }
        )
        legacy = event({"type": "user_message", "message": user})
        self.assertEqual(len(cb.segment_blocks([modern, legacy])), 1)
        self.assertEqual(len(cb.segment_blocks([legacy, modern])), 1)
        self.assertEqual(len(cb.segment_blocks([modern, modern])), 2)
