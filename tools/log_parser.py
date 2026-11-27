#!/usr/bin/env python3
"""Scan core container logs or Wireshark text dumps for failure markers.

Exit codes: 0 = clean, 1 = markers at/above --fail-on severity found,
2 = input problem (missing/empty log, bad arguments). Exit 2 is deliberate:
an unreadable log must never be mistaken for a clean one.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

SEVERITIES = ("info", "warning", "critical")

# NAS cause catalogue: code -> (name, severity, note). Extend as needed.
# Unlisted codes are reported as UNKNOWN_CAUSE_SEVERITY.
NAS_CAUSES = {
    3: ("Illegal UE", "warning", "Expected during negative registration tests."),
    19: ("ESM failure", "critical", "Session management failed inside the core."),
    27: ("Missing or unknown DNN", "warning", "Expected during negative DNN tests."),
}
UNKNOWN_CAUSE_SEVERITY = "warning"

# Core container log shape:  "... NAS-ESM cause #19 - ESM failure supi=... dnn=..."
LOG_NAS_RE = re.compile(
    r"(?P<proto>NAS[-\w]*)?\s*cause\s*#(?P<code>\d+)\s*-\s*(?P<text>.*?)(?=\s+\w+=|\s*$)",
    re.IGNORECASE,
)

# Wireshark text dump shape:  "5GSM cause: Missing or unknown DNN (0x1b)" / "(27)".
# The protocol prefix is required to avoid matching NGAP/SIP "Cause:" fields.
# Tuned to common dissector labels - check against your own dumps.
WIRESHARK_NAS_RE = re.compile(
    r"(?P<proto>5GMM|5GSM|EMM|ESM)\s+cause:\s*(?P<text>[^()\r\n]+?)\s*"
    r"\((?:0x(?P<hex>[0-9A-Fa-f]{1,2})|(?P<dec>\d{1,3}))\)",
    re.IGNORECASE,
)

GENERIC_MARKERS = (
    ("PYTHON_TRACEBACK", re.compile(r"Traceback \(most recent call last\)"),
     "Unhandled Python exception"),
    ("PROCESS_CRASH", re.compile(r"(?:\bpanic:|segmentation fault|core dumped|OOMKilled)", re.IGNORECASE),
     "Process crash or OOM kill"),
)

TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?")
NF_RE = re.compile(r"\[([A-Za-z0-9_-]+)\]")


@dataclass
class Finding:
    source: str
    line: int
    timestamp: str | None
    nf: str | None
    rule: str
    code: int | None
    text: str
    severity: str
    raw: str


def scan_line(line: str, lineno: int, source: str) -> list[Finding]:
    line = line.rstrip("\r\n")
    ts = TS_RE.search(line)
    nf = NF_RE.search(line)
    base = dict(
        source=source,
        line=lineno,
        timestamp=ts.group(0) if ts else None,
        nf=nf.group(1) if nf else None,
        raw=line.strip()[:300],
    )
    found: list[Finding] = []

    code = text = None
    rule = "NAS_CAUSE"
    m = LOG_NAS_RE.search(line)
    if m:
        code, text = int(m.group("code")), m.group("text").strip()
    else:
        m = WIRESHARK_NAS_RE.search(line)
        if m:
            rule = "NAS_CAUSE_WIRESHARK"
            code = int(m.group("hex"), 16) if m.group("hex") is not None else int(m.group("dec"))
            text = m.group("text").strip()
    if code is not None:
        catalogue_text, severity, _note = NAS_CAUSES.get(
            code, (None, UNKNOWN_CAUSE_SEVERITY, "Cause code not in catalogue.")
        )
        found.append(Finding(rule=rule, code=code, text=text or catalogue_text or "",
                             severity=severity, **base))

    for rule_id, pattern, description in GENERIC_MARKERS:
        if pattern.search(line):
            found.append(Finding(rule=rule_id, code=None, text=description,
                                 severity="critical", **base))
    return found


def scan_file(path: Path) -> tuple[list[Finding], int]:
    """Return (findings, non-blank line count)."""
    findings: list[Finding] = []
    non_blank = 0
    with path.open(encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, start=1):
            if line.strip():
                non_blank += 1
            findings.extend(scan_line(line, lineno, str(path)))
    return findings, non_blank


def summarize(findings: list[Finding]) -> dict:
    by_severity = {s: 0 for s in SEVERITIES}
    groups: dict[tuple, dict] = {}
    for f in findings:
        by_severity[f.severity] += 1
        key = (f.rule, f.code, f.text, f.severity)
        g = groups.setdefault(key, dict(rule=f.rule, code=f.code, text=f.text,
                                        severity=f.severity, count=0, first_line=f.line,
                                        first_source=f.source))
        g["count"] += 1
    ordered = sorted(groups.values(),
                     key=lambda g: (-SEVERITIES.index(g["severity"]), -g["count"]))
    return {"total": len(findings), "by_severity": by_severity, "groups": ordered}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scan logs for NAS cause codes and crash markers.")
    ap.add_argument("logs", nargs="+", type=Path, help="log files or Wireshark text dumps")
    ap.add_argument("--out", type=Path, help="write findings JSON here")
    ap.add_argument("--fail-on", default="critical",
                    help="comma-separated severities that give exit code 1, or 'none' (default: critical)")
    args = ap.parse_args(argv)

    fail_on = set() if args.fail_on.strip().lower() == "none" else \
        {s.strip().lower() for s in args.fail_on.split(",") if s.strip()}
    bad = fail_on - set(SEVERITIES)
    if bad:
        print(f"error: unknown severity in --fail-on: {', '.join(sorted(bad))}", file=sys.stderr)
        return 2

    findings: list[Finding] = []
    sources = []
    for path in args.logs:
        if not path.is_file():
            print(f"error: log not found: {path}", file=sys.stderr)
            return 2
        file_findings, non_blank = scan_file(path)
        if non_blank == 0:
            print(f"error: log is empty: {path} (cannot certify an empty log)", file=sys.stderr)
            return 2
        findings.extend(file_findings)
        sources.append({"path": str(path), "lines": non_blank})

    summary = summarize(findings)
    result = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": sources,
        "fail_on": sorted(fail_on),
        "summary": summary,
        "findings": [asdict(f) for f in findings],
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")

    scanned = sum(s["lines"] for s in sources)
    print(f"Scanned {scanned} lines in {len(sources)} file(s): "
          f"{summary['by_severity']['critical']} critical, "
          f"{summary['by_severity']['warning']} warning, {summary['by_severity']['info']} info")
    for g in summary["groups"]:
        label = f"#{g['code']} - {g['text']}" if g["code"] is not None else g["text"]
        print(f"  [{g['severity'].upper():8}] {g['count']:>3} x {g['rule']}: {label} "
              f"(first at line {g['first_line']})")

    blocking = [f for f in findings if f.severity in fail_on]
    if blocking:
        print(f"FAIL: {len(blocking)} marker(s) at severity {', '.join(sorted(fail_on))}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
