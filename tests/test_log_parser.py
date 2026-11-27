import json

import pytest

from tools import log_parser as lp

CORE_LOG = """\
2026-11-26 10:00:00.001 [CORE] INFO mock core listening on :8080
2026-11-26 10:00:01.100 [AMF] WARN NAS-5GMM cause #3 - Illegal UE supi=imsi-99999
2026-11-26 10:00:02.200 [SMF] WARN NAS-5GSM cause #27 - Missing or unknown DNN supi=imsi-1 dnn=x
2026-11-26 10:00:03.300 [SMF] ERROR NAS-ESM cause #19 - ESM failure supi=imsi-1 dnn=internet
"""


def scan(text, tmp_path, name="core.log"):
    p = tmp_path / name
    p.write_text(text)
    return lp.scan_file(p)


def test_extracts_exact_cause_code_and_text(tmp_path):
    findings, lines = scan(CORE_LOG, tmp_path)
    assert lines == 4
    by_code = {f.code: f for f in findings}
    assert set(by_code) == {3, 19, 27}
    assert by_code[19].text == "ESM failure"
    assert by_code[19].severity == "critical"
    assert by_code[19].nf == "SMF"
    assert by_code[19].line == 4
    assert by_code[19].timestamp == "2026-11-26 10:00:03.300"


def test_negative_test_causes_are_warnings_not_blockers(tmp_path):
    findings, _ = scan(CORE_LOG, tmp_path)
    sev = {f.code: f.severity for f in findings}
    assert sev[3] == "warning" and sev[27] == "warning"


def test_does_not_match_cause_19_without_hash_or_in_other_numbers(tmp_path):
    findings, _ = scan("INFO cause 19 mentioned\nINFO order #191 shipped\n", tmp_path)
    assert findings == []


def test_unknown_cause_code_is_reported_as_warning(tmp_path):
    findings, _ = scan("x [AMF] WARN NAS-5GMM cause #111 - Protocol error, unspecified\n", tmp_path)
    assert len(findings) == 1 and findings[0].code == 111 and findings[0].severity == "warning"


def test_wireshark_dump_hex_and_decimal(tmp_path):
    dump = (
        "        5GSM cause: Missing or unknown DNN (0x1b)\n"
        "        ESM cause: ESM failure (19)\n"
        "        NGAP Cause: radioNetwork (0)\n"
    )
    findings, _ = scan(dump, tmp_path, "cap.txt")
    assert [(f.code, f.rule) for f in findings] == [(27, "NAS_CAUSE_WIRESHARK"), (19, "NAS_CAUSE_WIRESHARK")]
    assert findings[1].severity == "critical"


def test_generic_crash_markers(tmp_path):
    findings, _ = scan("Traceback (most recent call last):\nkernel: OOMKilled pid 4\n", tmp_path)
    assert {f.rule for f in findings} == {"PYTHON_TRACEBACK", "PROCESS_CRASH"}
    assert all(f.severity == "critical" for f in findings)


def test_clean_log_exit_zero(tmp_path, capsys):
    p = tmp_path / "ok.log"
    p.write_text("2026-11-26 10:00:00 [CORE] INFO all good\n")
    assert lp.main([str(p)]) == 0


def test_critical_marker_exit_one_and_json_written(tmp_path):
    p = tmp_path / "core.log"
    p.write_text(CORE_LOG)
    out = tmp_path / "out" / "findings.json"
    assert lp.main([str(p), "--out", str(out)]) == 1
    data = json.loads(out.read_text())
    assert data["summary"]["by_severity"]["critical"] == 1
    assert data["fail_on"] == ["critical"]


def test_fail_on_warning_makes_negative_test_noise_blocking(tmp_path):
    p = tmp_path / "w.log"
    p.write_text("a [AMF] WARN NAS-5GMM cause #3 - Illegal UE\n")
    assert lp.main([str(p)]) == 0
    assert lp.main([str(p), "--fail-on", "critical,warning"]) == 1
    assert lp.main([str(p), "--fail-on", "none"]) == 0


def test_missing_or_empty_log_is_input_error_not_clean(tmp_path):
    assert lp.main([str(tmp_path / "nope.log")]) == 2
    empty = tmp_path / "empty.log"
    empty.write_text("\n  \n")
    assert lp.main([str(empty)]) == 2


def test_bad_severity_argument(tmp_path):
    p = tmp_path / "a.log"
    p.write_text("x\n")
    assert lp.main([str(p), "--fail-on", "sev1"]) == 2
