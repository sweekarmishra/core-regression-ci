#!/usr/bin/env python3
"""Cross-platform local pipeline run (Windows / macOS / Linux). Same stages as the Jenkinsfile.

  python scripts/run_local.py                 # Docker sandbox
  python scripts/run_local.py --no-docker     # run the mock core as a plain Python process
  python scripts/run_local.py --fault --no-docker   # inject NAS #19 -> expect REJECTED
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "artifacts"
VENV = ROOT / ".venv"
VPY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PORT = os.environ.get("CORE_PORT", "18080")
PROJECT = "core-ci-local"


def run(cmd, **kw):
    print("$", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], cwd=ROOT, **kw)


def wait_healthy(timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://localhost:{PORT}/health", timeout=2)
            return True
        except Exception:
            time.sleep(1)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image_tag", nargs="?", default="dev")
    ap.add_argument("--no-docker", action="store_true", help="run the mock core as a local process")
    ap.add_argument("--fault", action="store_true", help="make the core fail PDU sessions with NAS #19")
    ap.add_argument("--skip-install", action="store_true", help="do not pip install requirements")
    args = ap.parse_args()

    shutil.rmtree(ART, ignore_errors=True)
    (ART / "robot").mkdir(parents=True)
    env = {**os.environ, "CORE_PORT": PORT, "IMAGE_TAG": args.image_tag,
           "COMPOSE_PROJECT_NAME": PROJECT, "MOCK_INJECT_FAULT": "1" if args.fault else "0"}
    os.environ.update(env)

    # Checkout Code (bootstrap tooling)
    if not VPY.exists():
        if run([sys.executable, "-m", "venv", VENV]).returncode:
            return 2
    if not args.skip_install:
        if run([VPY, "-m", "pip", "install", "--quiet", "-r", "requirements.txt"]).returncode:
            print("pip install failed (offline?). Re-run with --skip-install if packages are already installed.")
            return 2

    if not args.no_docker and not shutil.which("docker"):
        print("Docker was not found on PATH. Install/start Docker Desktop, or run:\n"
              "  python scripts\\run_local.py --no-docker")
        return 2

    proc = None
    core_log = ART / "core.log"
    try:
        # Deploy Core Sandbox
        if args.no_docker:
            logfh = open(core_log, "w", encoding="utf-8")
            proc = subprocess.Popen([sys.executable, "-u", "mock_core/mock_core.py"], cwd=ROOT,
                                    stdout=logfh, stderr=subprocess.STDOUT, env=env)
        else:
            if run(["docker", "compose", "up", "-d", "--build", "--wait", "--wait-timeout", "90"]).returncode:
                print("Docker deploy failed. Is Docker Desktop running? Or use --no-docker.")
                return 2
        if not wait_healthy():
            print("Core did not become healthy.")
            return 2

        # Execute Automated Regression
        run([VPY, "-m", "robot", "--outputdir", ART / "robot", "--nostatusrc",
             "--variable", f"CORE_URL:http://localhost:{PORT}", "robot/tests"])
        if not (ART / "robot" / "output.xml").exists():
            print("Robot produced no output.xml")
            return 2

        # Parse Logs
        if proc:
            proc.terminate(); proc.wait(timeout=10); logfh.close(); proc = None
        else:
            out = run(["docker", "compose", "logs", "--no-color", "--no-log-prefix", "core"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
            core_log.write_text(out.stdout, encoding="utf-8")
        run([VPY, "-m", "tools.log_parser", core_log, "--out", ART / "findings.json"])
    finally:
        # Teardown Environment
        if proc:
            proc.terminate()
        if not args.no_docker:
            run(["docker", "compose", "down", "--volumes", "--remove-orphans"])

    # RTM sign-off
    rc = run([VPY, "-m", "tools.rtm_report",
              "--robot-output", ART / "robot" / "output.xml",
              "--requirements", "config/requirements.yaml",
              "--findings", ART / "findings.json",
              "--html", ART / "dashboard.html", "--json", ART / "rtm.json",
              "--build", "local", "--image-tag", args.image_tag]).returncode
    print(f"\nDashboard: {ART / 'dashboard.html'}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
