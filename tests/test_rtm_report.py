import json
import textwrap
from xml.sax.saxutils import quoteattr

from tools import rtm_report as rtm

REQS = textwrap.dedent("""\
    requirements:
      - {id: REQ-A-001, title: Alpha, mandatory: true}
      - {id: REQ-B-001, title: Beta, mandatory: true}
      - {id: REQ-O-001, title: Optional, mandatory: false}
""")


def robot_xml(tests):
    """tests: list of (name, status, [tags])  -> Robot 7 style output.xml"""
    body = ""
    for name, status, tags in tests:
        tag_xml = "".join(f"<tag>{t}</tag>" for t in tags)
        msg = "boom" if status == "FAIL" else ""
        body += (f'<test id="s1-t1" name={quoteattr(name)}>{tag_xml}'
                 f'<status status="{status}" start="2026-11-26T10:00:00" elapsed="0.5">{msg}</status></test>')
    return (f'<robot><suite id="s1" name="Tests"><suite id="s1-s1" name="Mod">{body}'
            f'<status status="PASS"/></suite><status status="PASS"/></suite></robot>')


def run(tmp_path, tests, findings=None, with_findings_arg=True):
    (tmp_path / "output.xml").write_text(robot_xml(tests))
    (tmp_path / "req.yaml").write_text(REQS)
    args = ["--robot-output", str(tmp_path / "output.xml"), "--requirements", str(tmp_path / "req.yaml"),
            "--html", str(tmp_path / "r.html"), "--json", str(tmp_path / "r.json")]
    if findings is not None:
        (tmp_path / "f.json").write_text(json.dumps(findings))
    if with_findings_arg:
        args += ["--findings", str(tmp_path / "f.json")]
    rc = rtm.main(args)
    return rc, json.loads((tmp_path / "r.json").read_text()), (tmp_path / "r.html").read_text()


CLEAN = {"fail_on": ["critical"], "findings": [], "summary": {"by_severity": {"critical": 0, "warning": 0, "info": 0}, "groups": []}}


def test_all_mandatory_pass_is_approved(tmp_path):
    rc, data, html = run(tmp_path, [("a", "PASS", ["REQ-A-001"]), ("b", "PASS", ["REQ-B-001"])], CLEAN)
    assert rc == 0 and data["verdict"] == "APPROVED"
    assert "Release sign-off: APPROVED" in html


def test_failed_test_rejects_and_names_requirement(tmp_path):
    rc, data, html = run(tmp_path, [("a", "PASS", ["REQ-A-001"]), ("b", "FAIL", ["REQ-B-001"])], CLEAN)
    assert rc == 1 and data["verdict"] == "REJECTED"
    assert any("REQ-B-001" in r for r in data["reasons"])
    assert "boom" in html


def test_uncovered_mandatory_requirement_blocks_signoff(tmp_path):
    rc, data, _ = run(tmp_path, [("a", "PASS", ["REQ-A-001"])], CLEAN)
    assert rc == 1
    assert any("REQ-B-001" in r and "NOT COVERED" in r for r in data["reasons"])


def test_optional_requirement_skipped_does_not_block(tmp_path):
    rc, data, _ = run(tmp_path, [("a", "PASS", ["REQ-A-001"]), ("b", "PASS", ["REQ-B-001"]),
                                 ("c", "SKIP", ["REQ-O-001"])], CLEAN)
    assert rc == 0
    opt = next(r for r in data["requirements"] if r["id"] == "REQ-O-001")
    assert opt["status"] == "NOT RUN"


def test_one_failing_test_fails_requirement_even_if_another_passes(tmp_path):
    rc, data, _ = run(tmp_path, [("a1", "PASS", ["REQ-A-001"]), ("a2", "FAIL", ["REQ-A-001"]),
                                 ("b", "PASS", ["REQ-B-001"])], CLEAN)
    assert rc == 1
    assert next(r for r in data["requirements"] if r["id"] == "REQ-A-001")["status"] == "FAIL"


def test_blocking_log_marker_rejects_even_if_all_tests_pass(tmp_path):
    findings = {"fail_on": ["critical"], "summary": {"by_severity": {"critical": 1}, "groups": []},
                "findings": [{"severity": "critical", "code": 19, "text": "ESM failure"}]}
    rc, data, _ = run(tmp_path, [("a", "PASS", ["REQ-A-001"]), ("b", "PASS", ["REQ-B-001"])], findings)
    assert rc == 1 and data["log_gate"] == "failed"
    assert any("#19 ESM failure" in r for r in data["reasons"])


def test_missing_findings_file_rejects_rather_than_skipping_gate(tmp_path):
    (tmp_path / "output.xml").write_text(robot_xml([("a", "PASS", ["REQ-A-001"]), ("b", "PASS", ["REQ-B-001"])]))
    (tmp_path / "req.yaml").write_text(REQS)
    rc = rtm.main(["--robot-output", str(tmp_path / "output.xml"), "--requirements", str(tmp_path / "req.yaml"),
                   "--findings", str(tmp_path / "absent.json"), "--html", str(tmp_path / "r.html")])
    assert rc == 1


def test_missing_robot_output_rejects_and_still_writes_html(tmp_path):
    (tmp_path / "req.yaml").write_text(REQS)
    rc = rtm.main(["--robot-output", str(tmp_path / "nope.xml"), "--requirements", str(tmp_path / "req.yaml"),
                   "--html", str(tmp_path / "r.html")])
    assert rc == 1 and "REJECTED" in (tmp_path / "r.html").read_text()


def test_untraced_tests_and_unknown_tags_are_surfaced(tmp_path):
    _, data, html = run(tmp_path, [("a", "PASS", ["REQ-A-001"]), ("b", "PASS", ["REQ-B-001"]),
                                   ("stray", "PASS", ["smoke"]), ("ghost", "PASS", ["REQ-Z-999"])], CLEAN)
    assert [t["name"] for t in data["untraced_tests"]] == ["stray"]
    assert data["unknown_tags"] == ["REQ-Z-999"]
    assert "Traceability gaps" in html


def test_html_escapes_test_names(tmp_path):
    _, _, html = run(tmp_path, [("<script>alert(1)</script>", "PASS", ["REQ-A-001"])], CLEAN)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_bad_requirements_file_is_exit_two(tmp_path):
    (tmp_path / "output.xml").write_text(robot_xml([]))
    (tmp_path / "req.yaml").write_text("requirements: []\n")
    assert rtm.main(["--robot-output", str(tmp_path / "output.xml"), "--requirements", str(tmp_path / "req.yaml"),
                     "--html", str(tmp_path / "r.html")]) == 2
