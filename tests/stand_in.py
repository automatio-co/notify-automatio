"""Stands in for Automatio and holds what the two tests share."""
import http.server
import json
import subprocess
import threading
import time

ANSWER = "1. Run du -sh /var/log/* to see what is large.\n2. Clear old journals; journalctl --vacuum-time=7d\n3. Check that logrotate runs every day."
JOINED = ANSWER.replace("\n", " | ")
seen = []


class Automatio(http.server.BaseHTTPRequestHandler):
    def handle_call(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        seen.append((self.command, self.path, body, self.headers["Authorization"]))
        looks = len([1 for call in seen if call[:2] == ("GET", self.path)])
        if self.command == "POST":
            status, answer = 202, {"jobId": f"example-{len(seen)}", "status": "running"}
        else:
            status, answer = 200, {"status": "completed", "result": ANSWER, "creditsSpent": 21} if looks > 1 else {"status": "running"}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = handle_call

    def log_message(self, *args):
        pass


threading.Thread(target=http.server.ThreadingHTTPServer(("0.0.0.0", 9900), Automatio).serve_forever, daemon=True).start()


def run(*command, text=None):
    done = subprocess.run(command, input=text, capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(f"{' '.join(command)}: {done.stdout}{done.stderr}")
    return done.stdout


def until(what, look, show, seconds=180):
    end = time.time() + seconds
    while time.time() < end:
        found = look()
        if found:
            print("ok", what, flush=True)
            return found
        time.sleep(2)
    print("calls:", seen)
    print(show())
    raise SystemExit(f"FAILED: {what}")


def goals():
    return [body["goal"] for method, _, body, _ in seen if method == "POST"]
