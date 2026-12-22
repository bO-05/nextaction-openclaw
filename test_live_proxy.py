#!/usr/bin/env python3
"""Live proxy tests: cap refusal and SSE synthesis, no network."""
import json
import unittest

import live_proxy
import threading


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
    p._lock = threading.Lock()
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

    def test_cap_holds_under_parallel_calls(self):
        p = make_proxy(5)
        results = []
        def hit():
            results.append(p.chat({"messages": []})[0])
        threads = [threading.Thread(target=hit) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count(200), 5)
        self.assertEqual(results.count(429), 15)

    def test_handler_exact_path_and_content_length(self):
        import http.client
        from http.server import ThreadingHTTPServer
        p = make_proxy(5)
        server = ThreadingHTTPServer(("127.0.0.1", 0),
                                     live_proxy.make_handler(p))
        t = threading.Thread(target=server.serve_forever,
                             daemon=True)
        t.start()
        try:
            port = server.server_address[1]
            def req(method, path, body=None, headers=None):
                c = http.client.HTTPConnection("127.0.0.1", port,
                                               timeout=5)
                c.request(method, path, body=body,
                          headers=headers or {})
                r = c.getresponse()
                data = r.read()
                c.close()
                return r.status, data
            # suffix path must not spend
            self.assertEqual(req("POST", "/evil/chat/completions",
                                 b"{}", {"Content-Length": "2"})[0],
                             404)
            # query string on the real route works
            body = json.dumps({"messages": []}).encode()
            self.assertEqual(
                req("POST", "/v1/chat/completions?x=1", body,
                    {"Content-Length": str(len(body))})[0], 200)
            # bad / huge / missing content-length refused, no hang
            self.assertEqual(req("POST", "/v1/chat/completions",
                                 b"{}", {"Content-Length": "abc"})[0],
                             413)
            self.assertEqual(
                req("POST", "/v1/chat/completions", b"{}",
                    {"Content-Length": str(10 ** 9)})[0], 413)
            self.assertEqual(req("GET", "/v1/models?x=1")[0], 200)
            self.assertEqual(req("GET", "/evil/models")[0], 404)
        finally:
            server.shutdown()


if __name__ == "__main__":
    unittest.main()
