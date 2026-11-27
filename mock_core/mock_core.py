#!/usr/bin/env python3
"""Minimal mock 5G core exposing a few SBI-style REST endpoints.

Stands in for a real AMF/SMF so the CI pipeline can be exercised locally.
Logs NAS cause codes in the same shape a container log would carry them.

Env:
  CORE_PORT          listen port (default 8080)
  CORE_LOG_FILE      optional file to also write logs to (stdout always used)
  MOCK_INJECT_FAULT  1 -> valid PDU session requests fail with NAS cause #19
"""
import json
import os
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

PORT = int(os.environ.get("CORE_PORT", "8080"))
LOG_FILE = os.environ.get("CORE_LOG_FILE", "")
INJECT_FAULT = os.environ.get("MOCK_INJECT_FAULT", "").lower() in ("1", "true", "yes")
KNOWN_DNNS = {"internet", "ims"}

_lock = threading.Lock()
registered = set()
sessions = {}
_ip_counter = [10]


def log(nf, level, msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    line = f"{ts} [{nf}] {level} {msg}"
    with _lock:
        print(line, flush=True)
        if LOG_FILE:
            os.makedirs(os.path.dirname(LOG_FILE) or ".", exist_ok=True)
            with open(LOG_FILE, "a") as fh:
                fh.write(line + "\n")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence default access log
        pass

    def _send(self, code, body=None, headers=None):
        payload = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def _json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length))
        except ValueError:
            return None

    # ---- routes -------------------------------------------------------
    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"status": "UP"})
        match = re.fullmatch(r"/nsmf-pdusession/v1/sm-contexts/([\w-]+)", self.path)
        if match:
            ctx = sessions.get(match.group(1))
            return self._send(200, ctx) if ctx else self._send(404, {"cause": "CONTEXT_NOT_FOUND"})
        self._send(404, {"cause": "NOT_FOUND"})

    def do_POST(self):
        body = self._json()
        if body is None:
            return self._send(400, {"cause": "MALFORMED_JSON"})
        if self.path == "/namf-comm/v1/ue-contexts/registration":
            return self._register(body)
        if self.path == "/nsmf-pdusession/v1/sm-contexts":
            return self._create_session(body)
        self._send(404, {"cause": "NOT_FOUND"})

    def do_DELETE(self):
        match = re.fullmatch(r"/nsmf-pdusession/v1/sm-contexts/([\w-]+)", self.path)
        if match and match.group(1) in sessions:
            ctx = sessions.pop(match.group(1))
            log("SMF", "INFO", f"PDU session released supi={ctx['supi']} ref={match.group(1)}")
            return self._send(204)
        self._send(404, {"cause": "CONTEXT_NOT_FOUND"})

    # ---- handlers -----------------------------------------------------
    def _register(self, body):
        supi = body.get("supi", "")
        if not supi.startswith("imsi-") or supi.startswith("imsi-999"):
            log("AMF", "WARN", f"NAS-5GMM cause #3 - Illegal UE supi={supi}")
            return self._send(403, {"cause": "ILLEGAL_UE"})
        registered.add(supi)
        log("AMF", "INFO", f"UE registered supi={supi}")
        self._send(201, {"supi": supi, "registrationState": "REGISTERED"})

    def _create_session(self, body):
        supi, dnn = body.get("supi", ""), body.get("dnn", "")
        if supi not in registered:
            log("SMF", "WARN", f"PDU session rejected, UE not registered supi={supi}")
            return self._send(403, {"cause": "UE_NOT_REGISTERED"})
        if dnn not in KNOWN_DNNS:
            log("SMF", "WARN", f"NAS-5GSM cause #27 - Missing or unknown DNN supi={supi} dnn={dnn}")
            return self._send(403, {"cause": "DNN_NOT_SUPPORTED"})
        if INJECT_FAULT:
            log("SMF", "ERROR", f"NAS-ESM cause #19 - ESM failure supi={supi} dnn={dnn}")
            return self._send(500, {"cause": "SYSTEM_FAILURE"})
        ref = str(uuid4())
        _ip_counter[0] += 1
        ctx = {"smContextRef": ref, "supi": supi, "dnn": dnn, "ipv4": f"10.60.0.{_ip_counter[0]}"}
        sessions[ref] = ctx
        log("SMF", "INFO", f"PDU session established supi={supi} dnn={dnn} ref={ref}")
        self._send(201, ctx, {"Location": f"/nsmf-pdusession/v1/sm-contexts/{ref}"})


if __name__ == "__main__":
    log("CORE", "INFO", f"mock core listening on :{PORT} fault_injection={INJECT_FAULT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
