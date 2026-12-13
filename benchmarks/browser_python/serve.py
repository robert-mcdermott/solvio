"""Standalone loopback benchmark. Run uv run -m benchmarks.browser_python.serve."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from deploy.analysis.bootstrap import analyze

HERE = Path(__file__).parent
RUNTIME = HERE / "node_modules" / "pyodide"
ASSETS = {
    "pyodide.mjs": "text/javascript",
    "pyodide.asm.mjs": "text/javascript",
    "pyodide.asm.wasm": "application/wasm",
    "pyodide-lock.json": "application/json",
    "python_stdlib.zip": "application/zip",
}


def fixtures():
    single = [[i % 37] for i in range(100)] + [[None]]
    pairs = [[i, i + i % 7] for i in range(2000)] + [[None, None]]
    for operation, rows in [
        ("bootstrap_mean", single),
        ("bootstrap_median", single),
        ("paired_change", pairs),
        ("bootstrap_mean", [[5], [5]]),
    ]:
        yield {"operation": operation, "rows": rows, "expected": analyze(rows, operation, 42)}


def assets():
    files = {"/" + name: (mime, (RUNTIME / name).read_bytes()) for name, mime in ASSETS.items()}
    files["/"] = (
        "text/html",
        b"""<!doctype html><meta charset="utf-8">
<title>Solvio browser Python benchmark</title><link rel="icon" href="data:,">
<h1>Browser Python benchmark</h1><p>Fixed synthetic bootstrap fixtures &middot; Seed 42</p>
<button id="start">Run benchmark</button> <button id="stop" disabled>Stop</button>
<pre role="status"></pre><script type="module" src="/bench.js"></script>""",
    )
    for script in ["bench.js", "worker.js"]:
        files["/" + script] = ("text/javascript", (HERE / script).read_bytes())
    files["/bootstrap.py"] = (
        "text/plain",
        (HERE.parents[1] / "deploy/analysis/bootstrap.py").read_bytes(),
    )
    files["/fixtures.json"] = ("application/json", json.dumps(list(fixtures())).encode())
    return files


def main():
    files = assets()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host") != "127.0.0.1:8437" or self.path not in files:
                self.send_error(404)
                return
            mime, data = files[self.path]
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
                "worker-src 'self'; connect-src 'self'; img-src data:; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 8437), Handler) as server:
        print("Open http://127.0.0.1:8437", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
