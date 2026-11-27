# Core Regression CI

Local CI pipeline that regression-tests a 5G core sandbox on every new image build or commit,
parses its logs for NAS failure causes, and produces an HTML dashboard with a Requirement
Traceability Matrix (RTM) and a release sign-off verdict.

```
webhook ─► Jenkins ─► Checkout Code ─► Deploy Core Sandbox ─► Execute Automated Regression
                                                                        │
          dashboard.html + rtm.json ◄─ RTM sign-off ◄─ Teardown ◄─ Parse Logs
```

| Step | Where |
|---|---|
| 1. Tests (Robot + RequestsLibrary; paramiko CLI) | `robot/tests/*.robot`, `robot/resources/`, `robot/libraries/CliLibrary.py` |
| 2. Log parser (`re`, NAS cause codes) | `tools/log_parser.py` |
| 3. Pipeline stages | `Jenkinsfile` (+ `scripts/`) |
| 4. Webhook triggers | `Jenkinsfile` `GenericTrigger`, `hooks/post-commit`, `scripts/fire_webhook.sh` |
| 5. Dashboard + RTM sign-off | `tools/rtm_report.py`, `config/requirements.yaml` |

## The sandbox

`mock_core/` is a small stand-in for an AMF/SMF (registration + PDU session over SBI-style REST) so the
pipeline runs anywhere. To test a real core, replace `build: ./mock_core` in `docker-compose.yml` with your
image and adjust the endpoint paths in `robot/resources/CoreKeywords.resource` and the log markers
in `tools/log_parser.py` to match its real logs. `MOCK_INJECT_FAULT=1` makes valid PDU sessions fail
with `NAS-ESM cause #19 - ESM failure`, which is how you demo a rejected release.

## Run it

```bash
scripts/run_local.sh              # whole pipeline, no Jenkins; needs docker + python3
MOCK_INJECT_FAULT=1 scripts/run_local.sh bad    # should end REJECTED
open artifacts/dashboard.html
python3 -m pytest                 # unit tests for the parser and RTM generator (no docker needed)
```

Individual pieces:

```bash
.venv/bin/python -m tools.log_parser artifacts/core.log --fail-on critical,warning
.venv/bin/robot --variable CLI_HOST:10.0.0.5 --variable CLI_USER:ops --variable CLI_KEY_FILE:~/.ssh/id_ed25519 robot/tests/cli_checks.robot
```

## Release sign-off rules

The verdict is **APPROVED** only if all of these hold, otherwise **REJECTED** (exit code 1, build fails):

1. Robot produced results and every *mandatory* requirement in `config/requirements.yaml` is PASS.
   A mandatory requirement with no linked test is `NOT COVERED` and blocks sign-off.
2. The log scan ran and found no markers at the blocking severity (default `critical`).
   A missing or empty log blocks sign-off, because an unreadable log is not a clean log.

Tests link to requirements by tag: `[Tags]    REQ-PDU-001`. Untagged tests and unknown IDs are listed
on the dashboard under "Traceability gaps". `warning`-level causes (#3, #27) are expected output of the
negative tests, so they do not block by default; change that with `--fail-on` in the Jenkinsfile.

## Jenkins setup

1. Install plugins: Pipeline, Git, **Generic Webhook Trigger**; optional HTML Publisher.
2. Agent needs git and Python 3.10+ on PATH (`python` on Windows, `python3` on Linux). The Jenkinsfile calls
   `scripts/stage.py`, so it runs on **Windows and Linux agents**. Build parameter `CORE_MODE=local` (default) runs the
   mock core as a Python process; `docker` needs docker + compose v2. Tick `INJECT_FAULT` to demo a REJECTED release.
3. New *Pipeline script from SCM* job pointing at this repo. Run it once manually so Jenkins registers the trigger.
4. Webhooks (token `core-regression`, change it in the `Jenkinsfile`):
   - **Code commit:** GitLab/GitHub webhook to `http://<jenkins>/generic-webhook-trigger/invoke?token=core-regression`,
     or locally `cp hooks/post-commit .git/hooks/`.
   - **New core image:** at the end of the image build job (or registry webhook) run
     `JENKINS_URL=http://<jenkins> scripts/fire_webhook.sh <image-tag>`. The tag is shown on the dashboard.
5. `pollSCM` is enabled as a fallback so commits are still picked up if a webhook is lost.
   Note the sandbox uses host port 18080, so `disableConcurrentBuilds()` is set.

## GitHub Actions (cloud copy of the pipeline)

`.github/workflows/regression.yml` runs the same five stages on every push to `main`, in docker mode, and uploads
`dashboard.html` as a build artifact (Actions tab, open the run, Artifacts). Use **Run workflow** with
`inject_fault` ticked to see a REJECTED run. The job fails when the release is rejected.

## Stage commands (identical everywhere)

```
python scripts/stage.py checkout | deploy | regression | parse | teardown | report
```
Environment: `CORE_MODE` (local|docker), `CORE_PORT`, `IMAGE_TAG`, `MOCK_INJECT_FAULT`, `CORE_URL`.

## Limits

- The Robot suites and the local runner have been run on Windows (10 tests: 9 passed, 1 skipped, also against the
  Render-hosted core). The `Jenkinsfile`, the GitHub Actions workflow and docker mode were written and their
  stage logic tested, but not yet run inside Jenkins or Actions. Expect small first-run fixes, most likely
  Jenkins plugin names.
- The Wireshark regex matches common dissector labels (`5GSM cause: ... (0x1b)`); check it against your own dumps.
- The SSH library rejects unknown host keys by default; `trust_unknown_host=True` is for lab use only.
