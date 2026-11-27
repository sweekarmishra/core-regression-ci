#!/usr/bin/env python3
"""Build the release dashboard: Robot results -> RTM -> sign-off verdict (HTML + JSON).

Exit codes: 0 = APPROVED, 1 = REJECTED, 2 = bad input (e.g. requirements file).
The HTML is always written, even for a REJECTED verdict, so the reasons are visible.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import yaml

REQ_TAG = re.compile(r"^REQ-[A-Z0-9]+-\d+$")
STATUS_CLASS = {"PASS": "pass", "FAIL": "fail", "SKIP": "skip", "NOT RUN": "skip",
                "NOT COVERED": "warn", "PARTIAL": "warn"}


# ---------------------------------------------------------------- inputs
def _elapsed(status_el) -> float:
    if status_el is None:
        return 0.0
    if status_el.get("elapsed"):                      # Robot 7
        return float(status_el.get("elapsed"))
    try:                                              # Robot 6: starttime/endtime
        fmt = "%Y%m%d %H:%M:%S.%f"
        start = datetime.strptime(status_el.get("starttime"), fmt)
        end = datetime.strptime(status_el.get("endtime"), fmt)
        return (end - start).total_seconds()
    except (TypeError, ValueError):
        return 0.0


def _read_test(el, suite_name: str) -> dict:
    tags = [t.text.strip() for t in el.findall("tag") if t.text] + \
           [t.text.strip() for t in el.findall("tags/tag") if t.text]
    status_el = el.find("status")
    return {
        "suite": suite_name,
        "name": el.get("name", ""),
        "status": (status_el.get("status") if status_el is not None else "NOT RUN") or "NOT RUN",
        "message": ((status_el.text or "").strip() if status_el is not None else ""),
        "elapsed": _elapsed(status_el),
        "tags": tags,
    }


def _walk(suite_el, path: list[str], out: list[dict]) -> None:
    path = path + [suite_el.get("name", "")]
    label = " / ".join(path[1:]) if len(path) > 1 else path[0]
    for child in suite_el:
        if child.tag == "suite":
            _walk(child, path, out)
        elif child.tag == "test":
            out.append(_read_test(child, label))


def read_robot_output(path: Path) -> tuple[list[dict], str | None]:
    """Return (tests, error). Works with Robot 6 and 7 output.xml."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        return [], f"{path}: {exc}"
    tests: list[dict] = []
    for suite in root.findall("suite"):
        _walk(suite, [], tests)
    return tests, None


def read_requirements(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    reqs = data.get("requirements")
    if not isinstance(reqs, list) or not reqs:
        raise ValueError("requirements file needs a non-empty 'requirements:' list")
    out = []
    for r in reqs:
        if not isinstance(r, dict) or not r.get("id") or not r.get("title"):
            raise ValueError(f"each requirement needs 'id' and 'title': {r!r}")
        out.append({"id": str(r["id"]).upper(), "title": str(r["title"]),
                    "spec": str(r.get("spec", "")), "mandatory": bool(r.get("mandatory", True))})
    return out


# ---------------------------------------------------------------- RTM
def requirement_status(tests: list[dict]) -> str:
    if not tests:
        return "NOT COVERED"
    states = [t["status"] for t in tests]
    if "FAIL" in states:
        return "FAIL"
    if all(s == "PASS" for s in states):
        return "PASS"
    if all(s in ("SKIP", "NOT RUN") for s in states):
        return "NOT RUN"
    return "PARTIAL"


def build_rtm(requirements, tests, findings, findings_error, robot_error):
    by_req: dict[str, list[dict]] = {}
    untraced_tests, unknown_tags = [], set()
    known = {r["id"] for r in requirements}
    for t in tests:
        reqs = [x.upper() for x in t["tags"] if REQ_TAG.match(x.upper())]
        if not reqs:
            untraced_tests.append(t)
        for rid in reqs:
            by_req.setdefault(rid, []).append(t)
            if rid not in known:
                unknown_tags.add(rid)

    rows = []
    for r in requirements:
        linked = by_req.get(r["id"], [])
        rows.append({**r, "status": requirement_status(linked), "tests": linked})

    reasons = []
    if robot_error:
        reasons.append(f"Robot results unreadable: {robot_error}")
    elif not tests:
        reasons.append("No test results found - the regression run did not produce any tests.")
    for r in rows:
        if r["mandatory"] and r["status"] != "PASS":
            reasons.append(f"Mandatory requirement {r['id']} is {r['status']}.")
    log_gate = "not evaluated"
    if findings_error:
        log_gate = "missing"
        reasons.append(f"Log analysis missing or unreadable: {findings_error}")
    elif findings is not None:
        fail_on = set(findings.get("fail_on") or ["critical"])
        blocking = [f for f in findings.get("findings", []) if f.get("severity") in fail_on]
        log_gate = "failed" if blocking else "passed"
        if blocking:
            labels = sorted({(f"#{f['code']} {f['text']}" if f.get("code") is not None else f["text"])
                             for f in blocking})
            reasons.append(f"{len(blocking)} blocking log marker(s): {', '.join(labels)}.")

    counts = {s: sum(1 for t in tests if t["status"] == s) for s in ("PASS", "FAIL", "SKIP")}
    return {
        "verdict": "REJECTED" if reasons else "APPROVED",
        "reasons": reasons,
        "log_gate": log_gate,
        "test_counts": {**counts, "total": len(tests)},
        "requirements": rows,
        "untraced_tests": untraced_tests,
        "unknown_tags": sorted(unknown_tags),
    }


# ---------------------------------------------------------------- HTML
def esc(value) -> str:
    return html.escape(str(value), quote=True)


def chip(status: str) -> str:
    return f'<span class="chip {STATUS_CLASS.get(status, "skip")}">{esc(status)}</span>'


CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1c2430;--mute:#5d6b7c;--line:#dde2e8;
--pass:#1a7f4b;--fail:#c0392b;--warn:#b7791f;--skip:#6b7788}
@media(prefers-color-scheme:dark){:root{--bg:#12161c;--card:#1b222b;--ink:#e6ebf1;--mute:#9aa8b8;
--line:#2c3643;--pass:#4cc38a;--fail:#ff7a6b;--warn:#f0b955;--skip:#8d9bae}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 10px}
.meta{color:var(--mute);margin-bottom:16px}
.verdict{border-radius:8px;padding:14px 16px;margin:12px 0;border:1px solid var(--line);
border-left:6px solid var(--skip);background:var(--card)}
.verdict.approved{border-left-color:var(--pass)}.verdict.rejected{border-left-color:var(--fail)}
.verdict b{font-size:18px}.verdict ul{margin:8px 0 0 18px;padding:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:12px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}
.card .n{font-size:24px;font-weight:600}.card .l{color:var(--mute);font-size:12px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);
border-radius:8px;overflow:hidden}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;color:var(--mute);text-transform:uppercase;letter-spacing:.04em}
tr:last-child td{border-bottom:0}
.chip{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;
border:1px solid currentColor}
.chip.pass{color:var(--pass)}.chip.fail{color:var(--fail)}.chip.warn{color:var(--warn)}.chip.skip{color:var(--skip)}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px}
.mute{color:var(--mute)}.msg{color:var(--fail);font-size:12.5px;margin-top:2px}
@media(max-width:640px){th:nth-child(3),td:nth-child(3){display:none}}
"""


def render_html(rtm: dict, findings: dict | None, meta: dict) -> str:
    approved = rtm["verdict"] == "APPROVED"
    tc = rtm["test_counts"]
    reqs = rtm["requirements"]
    mandatory = [r for r in reqs if r["mandatory"]]
    covered = sum(1 for r in reqs if r["tests"])
    sev = (findings or {}).get("summary", {}).get("by_severity", {})

    out = [f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
           f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>Core Regression Dashboard</title><style>{CSS}</style></head><body><main>"]
    out.append("<h1>Core Regression Dashboard</h1>")
    out.append(f"<div class='meta'>Build {esc(meta['build'])} · image <span class='mono'>{esc(meta['image_tag'])}</span>"
               f" · generated {esc(meta['generated'])}</div>")

    out.append(f"<div class='verdict {'approved' if approved else 'rejected'}'>"
               f"<b>Release sign-off: {esc(rtm['verdict'])}</b>")
    if rtm["reasons"]:
        out.append("<ul>" + "".join(f"<li>{esc(r)}</li>" for r in rtm["reasons"]) + "</ul>")
    else:
        out.append("<div class='mute'>All mandatory requirements pass and no blocking log markers were found.</div>")
    out.append("</div>")

    out.append("<div class='cards'>")
    for n, label in [
        (f"{tc['PASS']}/{tc['total']}", "tests passed"),
        (tc["FAIL"], "tests failed"),
        (tc["SKIP"], "tests skipped"),
        (f"{sum(1 for r in mandatory if r['status'] == 'PASS')}/{len(mandatory)}", "mandatory reqs passing"),
        (f"{covered}/{len(reqs)}", "requirements covered"),
        (sev.get("critical", "n/a"), "critical log markers"),
    ]:
        out.append(f"<div class='card'><div class='n'>{esc(n)}</div><div class='l'>{esc(label)}</div></div>")
    out.append("</div>")

    out.append("<h2>Requirement Traceability Matrix</h2><table><tr><th>Requirement</th><th>Status</th>"
               "<th>Spec</th><th>Linked tests</th></tr>")
    for r in reqs:
        tests = "".join(
            f"<div>{chip(t['status'])} {esc(t['name'])}</div>" for t in r["tests"]
        ) or "<span class='mute'>no linked tests</span>"
        prio = "" if r["mandatory"] else " <span class='mute'>(optional)</span>"
        out.append(f"<tr><td><span class='mono'>{esc(r['id'])}</span>{prio}<br>{esc(r['title'])}</td>"
                   f"<td>{chip(r['status'])}</td><td class='mute'>{esc(r['spec'])}</td><td>{tests}</td></tr>")
    out.append("</table>")

    out.append("<h2>Log analysis</h2>")
    groups = (findings or {}).get("summary", {}).get("groups", [])
    if rtm["log_gate"] in ("missing", "not evaluated"):
        out.append(f"<p class='mute'>Log gate {esc(rtm['log_gate'])}.</p>")
    elif not groups:
        out.append("<p class='mute'>No failure markers found.</p>")
    else:
        out.append("<table><tr><th>Severity</th><th>Marker</th><th>Count</th><th>First seen</th></tr>")
        for g in groups:
            label = f"#{g['code']} - {g['text']}" if g["code"] is not None else g["text"]
            cls = {"critical": "fail", "warning": "warn"}.get(g["severity"], "skip")
            out.append(f"<tr><td><span class='chip {cls}'>{esc(g['severity'])}</span></td>"
                       f"<td>{esc(label)}<div class='mute'>{esc(g['rule'])}</div></td>"
                       f"<td>{esc(g['count'])}</td><td class='mono'>line {esc(g['first_line'])}</td></tr>")
        out.append("</table>")

    gaps = []
    if rtm["unknown_tags"]:
        gaps.append("Tests tagged with requirement IDs missing from the baseline: " + ", ".join(rtm["unknown_tags"]))
    if rtm["untraced_tests"]:
        gaps.append("Tests with no requirement tag: " + ", ".join(t["name"] for t in rtm["untraced_tests"]))
    if gaps:
        out.append("<h2>Traceability gaps</h2><ul>" + "".join(f"<li>{esc(g)}</li>" for g in gaps) + "</ul>")

    out.append("<h2>All test results</h2><table><tr><th>Test</th><th>Status</th><th>Duration</th></tr>")
    all_tests = [t for r in reqs for t in r["tests"]] + rtm["untraced_tests"]
    seen = set()
    for t in all_tests:
        key = (t["suite"], t["name"])
        if key in seen:
            continue
        seen.add(key)
        msg = f"<div class='msg'>{esc(t['message'])}</div>" if t["message"] and t["status"] == "FAIL" else ""
        out.append(f"<tr><td>{esc(t['name'])}<div class='mute'>{esc(t['suite'])}</div>{msg}</td>"
                   f"<td>{chip(t['status'])}</td><td class='mono'>{t['elapsed']:.2f}s</td></tr>")
    out.append("</table></main></body></html>")
    return "".join(out)


# ---------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the RTM release dashboard.")
    ap.add_argument("--robot-output", type=Path, required=True, help="Robot Framework output.xml")
    ap.add_argument("--requirements", type=Path, required=True, help="requirements.yaml baseline")
    ap.add_argument("--findings", type=Path, help="findings.json from log_parser.py (omit to skip the log gate)")
    ap.add_argument("--html", type=Path, required=True, help="dashboard output path")
    ap.add_argument("--json", type=Path, help="machine-readable RTM output path")
    ap.add_argument("--build", default="local", help="build identifier shown on the dashboard")
    ap.add_argument("--image-tag", default="unknown", help="core image tag under test")
    args = ap.parse_args(argv)

    try:
        requirements = read_requirements(args.requirements)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"error: cannot read requirements: {exc}", file=sys.stderr)
        return 2

    tests, robot_error = read_robot_output(args.robot_output)

    findings, findings_error = None, None
    if args.findings:
        try:
            findings = json.loads(args.findings.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            findings_error = f"{args.findings}: {exc}"

    rtm = build_rtm(requirements, tests, findings, findings_error, robot_error)
    meta = {"build": args.build, "image_tag": args.image_tag,
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}

    args.html.parent.mkdir(parents=True, exist_ok=True)
    args.html.write_text(render_html(rtm, findings, meta), encoding="utf-8")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({**meta, **rtm}, indent=2), encoding="utf-8")

    print(f"Release sign-off: {rtm['verdict']}  ({rtm['test_counts']['PASS']}/{rtm['test_counts']['total']} tests passed)")
    for reason in rtm["reasons"]:
        print(f"  - {reason}")
    print(f"Dashboard: {args.html}")
    return 0 if rtm["verdict"] == "APPROVED" else 1


if __name__ == "__main__":
    sys.exit(main())
