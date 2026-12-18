"""내 PC 전용 서버: 화면을 열고, 버튼으로 '새 날짜 데이터 받기'·'깃허브에 올리기'를 실행한다.

실행:  python3 serve.py   →  http://127.0.0.1:8782
(127.0.0.1 에서만 열리며 외부에서 접근할 수 없습니다.)
"""
import json
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import update_data

HERE = Path(__file__).parent
PORT = 8782
S = {"running": False, "log": [], "error": None}


def job():
    S.update(running=True, log=[], error=None)
    try:
        update_data.run(lambda m: S["log"].append(m))
    except Exception as e:
        S["error"] = str(e)
    S["running"] = False


def push():
    out = []
    for cmd in (["git", "add", "data.js"],
                ["git", "commit", "-m", "data: 새 날짜 데이터 반영"],
                ["git", "push"]):
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        out.append((r.stdout + r.stderr).strip())
        if r.returncode and cmd[1] != "commit":
            return False, "\n".join(out)
    return True, "\n".join(out)


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(HERE), **k)

    def _local(self):
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def _json(self, o, code=200):
        b = json.dumps(o, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/status"):
            return self._json({"local": True, **S})
        super().do_GET()

    def do_POST(self):
        if not self._local():
            return self._json({"error": "forbidden"}, 403)
        if self.path == "/api/update":
            if not S["running"]:
                threading.Thread(target=job, daemon=True).start()
            return self._json({"started": True})
        if self.path == "/api/push":
            ok, msg = push()
            return self._json({"ok": ok, "msg": msg})
        self._json({"error": "not found"}, 404)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"열기: http://127.0.0.1:{PORT}   (끝내려면 Ctrl+C)")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
