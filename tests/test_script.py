"""python3 -m unittest tests/test_script.py"""
import contextlib
import http.server
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import notify_automatio as script  # noqa: E402

ANSWER = "1. Look; carefully\n\n2. Clean up ü"


class Service:
    """Stands in for Automatio."""

    def __init__(self, *answers):
        calls = self.calls = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                calls.append((self.command, self.path, json.loads(body or b"null"), self.headers["Authorization"]))
                status, answer = answers[min(len(calls), len(answers)) - 1]
                data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_POST = do_GET

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.api = script.Automatio(" key ", base_url=self.url, pause=0)


class Calls(unittest.TestCase):
    def test_a_start_is_repeated_with_the_same_key(self):
        service = Service((502, b"<html>"), (202, {"jobId": "t"}))
        self.assertEqual(service.api.start("Look", "k1"), "t")
        self.assertEqual(service.calls, [("POST", "/agent", {"goal": "Look", "idempotencyKey": "k1"}, "Bearer key")] * 2)

    def test_a_refusal_says_why(self):
        for answer, words in (((401, {}), "The API key is wrong"), ((402, {"error": "No credits left."}), "No credits left."), ((500, b""), "(500)"), ((200, b"[]"), "(200)")):
            with self.assertRaises(script.AutomatioError) as caught:
                Service(answer).api.get("t")
            self.assertIn(words, str(caught.exception))
        with self.assertRaises(script.AutomatioError) as caught:
            script.Automatio("key", base_url="http://127.0.0.1:1", pause=0).get("t")
        self.assertIn("Could not reach Automatio", str(caught.exception))

    def test_the_comment(self):
        say = lambda **task: script.comment({"jobId": "t", "status": "completed", **task})  # noqa: E731
        self.assertEqual(say(result=ANSWER), "1. Look; carefully | 2. Clean up ü https://automatio.ai/chat/t")
        self.assertIn("without an answer", say(result=None))
        self.assertIn("may not be complete", say(result="x", stoppedEarly="budget"))
        self.assertIn("in Automatio only", say(result="x", resultWithheld=True))
        self.assertIn("has a question", say(status="awaiting_input"))
        self.assertIn("ended as failed", say(status="failed"))
        self.assertEqual(len(say(result="ü" * 9000)), 2000)


class Command(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.pipe = f"{self.folder}/nagios.cmd"
        os.mkfifo(self.pipe)
        self.reader = os.open(self.pipe, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, self.reader)
        pathlib.Path(f"{self.folder}/key").write_text("test-key\n")
        os.environ["AUTOMATIO_LOOK_SECONDS"] = "0.05"

    def run_it(self, service, *more, type="PROBLEM", since="1"):
        os.environ["AUTOMATIO_BASE_URL"] = service.url
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = script.main(["--key-file", f"{self.folder}/key", "--type", type, "--host", "web-1", "--service", "Disk /var", "--state", "CRITICAL", "--since", since,
                                "--output", "97% used", "--long-output", "a\\nb", "--state-dir", f"{self.folder}/state", "--command-file", self.pipe, *more])
        return code, out.getvalue(), err.getvalue()

    def heard(self):
        for _ in range(100):
            with contextlib.suppress(BlockingIOError):
                text = os.read(self.reader, 9000)
                if text:
                    return text.decode()
            time.sleep(0.05)
        self.fail("nothing arrived")

    def test_a_problem_gets_its_answer_once(self):
        service = Service((202, {"jobId": "t"}), (200, {"status": "running"}), (200, {"status": "completed", "result": ANSWER}))
        self.assertEqual(self.run_it(service), (0, "Task started: https://automatio.ai/chat/t\n", ""))
        self.assertRegex(self.heard(), r"^\[\d+\] ADD_SVC_COMMENT;web-1;Disk /var;1;Automatio;1. Look; carefully \| 2. Clean up ü https://automatio.ai/chat/t\n$")
        self.assertTrue(service.calls[0][2]["goal"].endswith("\n\nService problem\nHost: web-1\nService: Disk /var\nState: CRITICAL\nOutput: 97% used\nDetails: a\nb"))
        self.assertIn("handed over already", self.run_it(service)[1])
        self.assertIn("Task started", self.run_it(Service((202, {"jobId": "u"})), since="2")[1])
        self.assertIn("Task started", self.run_it(Service((202, {"jobId": "v"})), type="CUSTOM")[1])
        self.assertIn("not RECOVERY", self.run_it(service, type="RECOVERY")[1])

    def test_a_failed_start_can_be_repeated(self):
        code, _, err = self.run_it(Service((401, {})))
        self.assertEqual((code, "The API key is wrong" in err), (2, True))
        self.assertIn("Task started", self.run_it(Service((202, {"jobId": "t"}), (200, {"status": "completed", "result": "x"})))[1])

    def test_wrong_settings_are_told(self):
        service = Service((202, {"jobId": "t"}))
        self.assertIn("is not the command file", self.run_it(service, "--command-file", f"{self.folder}/key")[2])
        self.assertIn("could not be read", self.run_it(service, "--key-file", f"{self.folder}/nothing")[2])
        self.assertEqual(service.calls, [])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            script.main(["--key-file", "x", "--type", "PROBLEM", "--host", "h", "--state", "DOWN", "--since", "1"])

    def test_old_marks_go(self):
        folder = f"{self.folder}/marks"
        self.assertEqual([script.first_time(folder, "a"), script.first_time(folder, "a")], [True, False])
        os.utime(f"{folder}/a", (time.time() - 40 * 86400,) * 2)
        self.assertTrue(script.first_time(folder, "a"))


if __name__ == "__main__":
    unittest.main()
