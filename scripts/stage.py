#!/usr/bin/env python3
"""One command per pipeline stage, identical on Windows, Linux and macOS.

  python scripts/stage.py checkout | deploy | regression | parse | teardown | report

Env:
  CORE_MODE            local (default: mock core as a Python process) | docker (docker compose)
  CORE_PORT            default 18080
  IMAGE_TAG            shown on the dashboard (default dev)
  BUILD_NUMBER         shown on the dashboard (default local)
  MOCK_INJECT_FAULT    1 -> core fails PDU sessions with NAS cause #19
  CORE_URL             regression target; default http://localhost:<CORE_PORT>
  ROBOT_EXTRA          extra robot arguments, e.g. "--include smoke"

Exit codes: 0 ok, 1 stage found a problem (failed marker / rejected), 2 stage could not run.
"""
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "artifacts"
VENV = ROOT / ".venv"
VPY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PIDFILE = ART / "core.pid"
CORE_LOG = ART / "core.log"

MODE = os.environ.get("CORE_MODE", "local").strip().lower()
PORT = os.environ.get("CORE_PORT", "18080")
PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "core-ci-local")
os.environ.setdefault("COMPOSE_PROJECT_NAME", PROJECT)
os.environ.setdefault("CORE_PORT", PORT)


def run(cmd, **kw):
    print("$", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], cwd=ROOT, **kw)


def need_docker():
    if not shutil.which("docker"):
        print("CORE_MODE=docker but docker was not found on PATH. "
              "Install Docker, or use CORE_MODE=local.", file=sys.stderr)
        return False
    return True


def wait_healthy(timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://localhost:{PORT}/health", timeout=2)
            return True
        except Exception:
            time.sleep(1)
    return False


def checkout():
    """Fresh artifacts folder, Python environment, tooling unit tests."""
    shutil.rmtree(ART, ignore_errors=True)
    (ART / "robot").mkdir(parents=True)
    if not VPY.exists() and run([sys.executable, "-m", "venv", VENV]).returncode:
        return 2
    if run([VPY, "-m", "pip", "install", "--quiet", "-r", "requirements.txt"]).returncode:
        return 2
    return 1 if run([VPY, "-m", "pytest", "-q"]).returncode else 0


def deploy():
    ART.mkdir(exist_ok=True)
    if MODE == "docker":
        if not need_docker():
            return 2
        if run(["docker", "compose", "up", "-d", "--build", "--wait", "--wait-timeout", "90"]).returncode:
            return 2
    else:
        teardown()  # never leave an older core holding the port
        logfh = open(CORE_LOG, "w", encoding="utf-8")
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        proc = subprocess.Popen([sys.executable, "-u", "mock_core/mock_core.py"], cwd=ROOT,
                                stdin=subprocess.DEVNULL, stdout=logfh, stderr=subprocess.STDOUT,
                                env=os.environ.copy(), **kw)
        PIDFILE.write_text(str(proc.pid))
    if not wait_healthy():
        print("Core did not become healthy within 90 s.", file=sys.stderr)
        return 2
    print(f"Core sandbox up (mode={MODE}, port={PORT}, image_tag={os.environ.get('IMAGE_TAG', 'dev')})")
    return 0


def regression():
    """Run Robot. Test failures do not fail this stage: output.xml is the source of truth for sign-off."""
    (ART / "robot").mkdir(parents=True, exist_ok=True)
    url = os.environ.get("CORE_URL") or f"http://localhost:{PORT}"
    cmd = [VPY, "-m", "robot", "--outputdir", ART / "robot", "--nostatusrc",
           "--variable", f"CORE_URL:{url}", *shlex.split(os.environ.get("ROBOT_EXTRA", ""))]
    cmd.append("robot/tests")
    run(cmd)
    if not (ART / "robot" / "output.xml").exists():
        print("Robot produced no output.xml", file=sys.stderr)
        return 2
    return 0


def parse():
    """Collect the core log, then scan it. Exit 1 if a blocking marker is found."""
    ART.mkdir(exist_ok=True)
    if MODE == "docker":
        if not need_docker():
            return 2
        out = run(["docker", "compose", "logs", "--no-color", "--no-log-prefix", "core"],
                  capture_output=True, text=True, encoding="utf-8", errors="replace")
        CORE_LOG.write_text(out.stdout, encoding="utf-8")
    return run([VPY, "-m", "tools.log_parser", CORE_LOG, "--out", ART / "findings.json"]).returncode


def teardown():
    """Idempotent: safe when nothing is running."""
    if MODE == "docker":
        if shutil.which("docker"):
            run(["docker", "compose", "down", "--volumes", "--remove-orphans"])
        return 0
    if PIDFILE.exists():
        try:
            pid = int(PIDFILE.read_text().strip())
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                os.kill(pid, signal.SIGTERM)
            print(f"Stopped mock core (pid {pid})")
        except (ValueError, ProcessLookupError, PermissionError, OSError):
            pass
        PIDFILE.unlink(missing_ok=True)
    return 0


def report():
    """Build the RTM dashboard. Exit 1 = REJECTED."""
    cmd = [VPY, "-m", "tools.rtm_report",
           "--robot-output", ART / "robot" / "output.xml",
           "--requirements", "config/requirements.yaml",
           "--html", ART / "dashboard.html", "--json", ART / "rtm.json",
           "--build", os.environ.get("BUILD_NUMBER", "local"),
           "--image-tag", os.environ.get("IMAGE_TAG", "dev"),
           # always passed: a missing findings.json makes the report fail closed (REJECTED)
           "--findings", ART / "findings.json"]
    rc = run(cmd).returncode
    return rc


STAGES = {"checkout": checkout, "deploy": deploy, "regression": regression,
          "parse": parse, "teardown": teardown, "report": report}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in STAGES:
        print(__doc__)
        sys.exit(2)
    sys.exit(STAGES[sys.argv[1]]())
