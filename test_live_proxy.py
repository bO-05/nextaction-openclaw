#!/usr/bin/env python3
"""Live proxy tests: cap refusal and SSE synthesis, no network."""
import json
import unittest

import live_proxy


class FakeHelper:
    def call(self, method, path, body=None):
        return 200, {"id": "x", "model": body["model"],
                     "usage": {"prompt_tokens": 10,
                               "completion_tokens": 2},
                     "choices": [{"finish_reason": "stop",
                                  "message": {"role": "assistant",
                                              "content": "hi"}}]}


def make_proxy(max_requests=2):
    p = live_proxy.Proxy.__new__(live_proxy.Proxy)
    p.helper = FakeHelper()
    p.model = "mistral-small-2603"
    p.max_requests = max_requests
    p.log_path = None
    p.requests = 0
    p.prompt_tokens = 0
    p.completion_tokens = 0
    return p


class LiveProxyTests(unittest.TestCase):
    def test_cap_refuses_beyond_max_requests(self):
        p = make_proxy(2)
        body = {"messages": [], "max_tokens": 99999}
        status, payload, _ = p.chat(dict(body))
        self.assertEqual(status, 200)
        p.chat(dict(body))
        status, payload = p.chat(dict(body))
        self.assertEqual(status, 429)
        self.assertIn("cap reached", payload["error"]["message"])
        self.assertEqual(p.prompt_tokens, 20)

    def test_sse_synthesis_carries_content_and_done(self):
        payload = {"id": "x", "model": "m", "usage": {"total_tokens": 3},
                   "choices": [{"finish_reason": "stop",
                                "message": {"content": "hello"}}]}
        text = live_proxy.sse_from_completion(payload).decode()
        self.assertIn("hello", text)
        self.assertTrue(text.endswith("data: [DONE]\n\n"))
        first = json.loads(text.splitlines()[0][6:])
        self.assertEqual(first["choices"][0]["delta"]["content"],
                         "hello")


if __name__ == "__main__":
    unittest.main()
