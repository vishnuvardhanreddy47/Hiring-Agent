#!/usr/bin/env python3
"""Backend for the Hiring Desk web app (Python standard library only - nothing to install).

  GET  /              -> frontend (web/index.html and its assets)
  GET  /api/health    -> {"ok": true}
  GET  /api/sample    -> sample job description, resumes and availability
  POST /api/run       -> runs the 5-agent pipeline, returns shortlist + trace as JSON
"""
import argparse, json, re, shutil, sys, tempfile, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from agents.coordinator import PipelineCoordinator  # noqa: E402

WEB = ROOT / "web"
MAX_BODY = 8 * 1024 * 1024
MAX_RESUMES = 100
MAX_RESUME_CHARS = 200_000
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json"}


class BadRequest(Exception):
    pass


def sample_payload() -> dict:
    data = ROOT / "data"
    resumes = [{"filename": p.name, "text": p.read_text(encoding="utf-8", errors="ignore")}
               for p in sorted((data / "resumes").iterdir()) if p.suffix in (".txt", ".md")]
    return {"jd_text": (data / "job_description.txt").read_text(encoding="utf-8"),
            "availability_text": (data / "availability.json").read_text(encoding="utf-8"),
            "resumes": resumes}


def validate_availability(text: str) -> None:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise BadRequest(f"Availability is not valid JSON: {e}")
    slots = data.get("interviewer_slots") if isinstance(data, dict) else None
    if not isinstance(slots, list) or not slots:
        raise BadRequest("Availability JSON needs a non-empty 'interviewer_slots' list.")
    for s in slots:
        for k in ("slot_id", "date", "start", "end", "interviewer"):
            if k not in s:
                raise BadRequest(f"Every interviewer slot needs '{k}' (problem in: {s}).")


def safe_name(name: str, used: set) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "_", Path(str(name)).name) or "resume.txt"
    if not base.lower().endswith((".txt", ".md")):
        base += ".txt"
    stem, ext, n, out = base.rsplit(".", 1)[0], "." + base.rsplit(".", 1)[1], 1, base
    while out in used:
        n += 1
        out = f"{stem}_{n}{ext}"
    used.add(out)
    return out


def run_pipeline(payload: dict) -> dict:
    jd = (payload.get("jd_text") or "").strip()
    resumes = payload.get("resumes") or []
    if not jd:
        raise BadRequest("Please provide a job description.")
    if not resumes:
        raise BadRequest("Please add at least one resume.")
    if len(resumes) > MAX_RESUMES:
        raise BadRequest(f"At most {MAX_RESUMES} resumes per run.")
    avail = payload.get("availability_text") or ""
    validate_availability(avail)
    try:
        top_k = max(1, min(int(payload.get("top_k", 5)), 50))
        interviews = max(0, min(int(payload.get("interviews", 5)), 50))
    except (TypeError, ValueError):
        raise BadRequest("top_k and interviews must be numbers.")

    work = Path(tempfile.mkdtemp(prefix="hiringdesk_"))
    try:
        (work / "resumes").mkdir()
        (work / "jd.txt").write_text(jd, encoding="utf-8")
        (work / "availability.json").write_text(avail, encoding="utf-8")
        used: set = set()
        for r in resumes:
            text = str(r.get("text", ""))[:MAX_RESUME_CHARS]
            (work / "resumes" / safe_name(r.get("filename", "resume.txt"), used)).write_text(text, encoding="utf-8")
        coord = PipelineCoordinator(work / "jd.txt", work / "resumes", work / "availability.json",
                                    work / "out", top_k=top_k, interviews=interviews,
                                    demo_bias=bool(payload.get("demo_bias")))
        final = coord.run()
        m = coord.memory
        pool = []
        for c in m.pool.values():
            p = c.profile
            pool.append({"candidate_id": c.candidate_id, "file": c.source_file, "stage": c.stage,
                         "name": p.name if p else "", "years": p.total_years if p else None,
                         "degree": p.highest_degree if p else "", "skills": p.skills if p else [],
                         "redacted": p.redacted_fields if p else [], "score": c.total_score if p else None,
                         "rank": c.rank, "errors": c.errors})
        return {"result": final, "pool": pool, "events": m.events, "tool_calls": m.tool_calls,
                "stage_results": coord.stage_results,
                "markdown": (work / "out" / "ranked_shortlist.md").read_text(encoding="utf-8")}
    finally:
        shutil.rmtree(work, ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "HiringDesk/1.0"

    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/health":
            return self._json(200, {"ok": True})
        if path == "/api/sample":
            return self._json(200, sample_payload())
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (WEB / rel).resolve()
        if WEB.resolve() not in target.parents or not target.is_file():
            return self._json(404, {"error": "not found"})
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(target.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/api/run":
            return self._json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0 or length > MAX_BODY:
                raise BadRequest("Request body is empty or larger than 8 MB.")
            try:
                payload = json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                raise BadRequest("Body must be valid JSON.")
            self._json(200, run_pipeline(payload))
        except BadRequest as e:
            self._json(400, {"error": str(e)})
        except (ValueError, RuntimeError) as e:       # e.g. no usable resumes / no requirements in the JD
            self._json(422, {"error": str(e)})
        except Exception as e:                        # pragma: no cover
            self._json(500, {"error": f"Unexpected server error: {e}"})

    def log_message(self, fmt, *args):
        sys.stderr.write("[server] " + fmt % args + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--open", action="store_true", help="open the browser automatically")
    a = ap.parse_args()
    httpd = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{a.host}:{a.port}"
    print(f"Hiring Desk running at {url}   (Ctrl+C to stop)")
    if a.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
