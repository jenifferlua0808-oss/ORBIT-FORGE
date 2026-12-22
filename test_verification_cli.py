"""verify_mission.py: the command-line entry point (no Streamlit required)."""

import json

import pytest

import verify_mission
from expert_system.verification_scenarios import VERIFICATION_SCENARIOS
from vhelpers import v2


def run(argv, capsys):
    code = verify_mission.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_list_shows_every_scenario(capsys):
    code, out, _ = run(["--list"], capsys)
    assert code == 0
    for name in VERIFICATION_SCENARIOS:
        assert name in out


@pytest.mark.parametrize("token, exit_code", [("V1", 0), ("V2", 0), ("V3", 1)])
def test_exit_status_reports_the_software_run_failures(token, exit_code, capsys):
    code, out, _ = run(["--scenario", token], capsys)
    assert code == exit_code
    assert "not a certification" in out


def test_json_output_is_complete_and_valid(capsys):
    code, out, _ = run(["--scenario", "V2", "--format", "json"], capsys)
    data = json.loads(out)
    assert len(data["verification_records"]) == 45
    assert data["scope_notice"]


def test_markdown_and_html_output(capsys, tmp_path):
    target = tmp_path / "r.html"
    code, out, _ = run(["--scenario", "V3", "--format", "html", "--out", str(target)], capsys)
    assert code == 1 and out == ""
    assert "<html" in target.read_text(encoding="utf-8")
    _, md, _ = run(["--scenario", "V2", "--format", "markdown"], capsys)
    assert "Mission Overview" in md


def test_facts_file_with_missing_parameters_reports_them_instead_of_inventing_them(capsys, tmp_path):
    f = tmp_path / "m.json"
    f.write_text(json.dumps({"payload_type": "synthetic_aperture_radar_sar", "orbit_altitude_km": 550}))
    code, out, _ = run(["--facts", str(f)], capsys)
    assert code == 0
    assert "missing requirement" in out


def test_no_inference_flag_leaves_rule_derived_checks_unevaluated(capsys, tmp_path):
    f = tmp_path / "m.json"
    f.write_text(json.dumps(v2()))
    _, with_rules, _ = run(["--facts", str(f), "--format", "json"], capsys)
    _, without, _ = run(["--facts", str(f), "--format", "json", "--no-inference"], capsys)
    a = {r["verification_id"]: r["status"] for r in json.loads(with_rules)["verification_records"]}
    b = {r["verification_id"]: r["status"] for r in json.loads(without)["verification_records"]}
    assert a["VER-MSN-001"] != b["VER-MSN-001"]          # needs the rule-derived minimum form factor


@pytest.mark.parametrize("argv", [["--scenario", "nope"], ["--facts", "/does/not/exist.json"]])
def test_usage_errors_exit_with_status_two(argv, capsys):
    code, _, err = run(argv, capsys)
    assert code == 2 and err


def test_facts_file_must_hold_a_json_object(capsys, tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("[1, 2]")
    code, _, err = run(["--facts", str(f)], capsys)
    assert code == 2 and "JSON object" in err


def test_no_source_is_a_usage_error():
    with pytest.raises(SystemExit) as exc:
        verify_mission.main([])
    assert exc.value.code == 2
