import json
import unittest
from unittest.mock import MagicMock, patch

import strata_client


class StrataClientTests(unittest.TestCase):
    def test_reasoning_effort_is_sent_to_strata(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.iter_lines.return_value = [b"data: [DONE]"]
        for effort in ("off", "low", "high", "xhigh"):
            with self.subTest(effort=effort), patch.object(strata_client.requests, "post", return_value=response) as post:
                strata_client.chat([{"role": "user", "content": "Hello"}], [], reasoning_effort=effort)
                self.assertEqual(post.call_args.kwargs["json"]["reasoning_effort"], effort)
        with self.assertRaises(ValueError):
            strata_client.chat([], [], reasoning_effort="invalid")

    def test_streamed_tool_arguments(self):
        response = MagicMock()
        response.__enter__.return_value = response
        events = [
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call_1", "function": {"name": "search", "arguments": '{"query":'}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"weather"}'}}]}}]},
        ]
        response.iter_lines.return_value = [b"data: " + json.dumps(event).encode() for event in events] + [b"data: [DONE]"]
        with patch.object(strata_client.requests, "post", return_value=response):
            content, calls = strata_client.chat([{"role": "user", "content": "Hello"}], [])
        self.assertEqual(content, [])
        self.assertEqual(json.loads(calls[0]["function"]["arguments"]), {"query": "weather"})
        self.assertEqual(calls[0]["id"], "call_1")

    def test_image_conversion(self):
        message = strata_client.openai_message({"role": "user", "content": "Describe", "images": ["/9j/abc"]})
        self.assertEqual(message["content"][1]["image_url"]["url"], "data:image/jpeg;base64,/9j/abc")


if __name__ == "__main__":
    unittest.main()
