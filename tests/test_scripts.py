"""데이터 스크립트가 잘못된 입력에도 멈추지 않는지 확인합니다 (DB·모델 없이)."""

import argparse

import pytest

from api.scripts import eval_consult, ingest_aihub

Q_KEYS, A_KEYS = ["qa.input"], ["qa.output"]


def write(folder, name, text, encoding="utf-8"):
    (folder / name).write_bytes(text.encode(encoding))


def test_ingest_skips_unreadable_files(tmp_path):
    good = '{"qa": {"input": "강아지가 토했어요\\u0000", "output": "답"}}'
    write(tmp_path, "a_empty.json", "")
    write(tmp_path, "b_broken.json", "{")
    write(tmp_path, "c_cp949.json", '{"qa": {"input": "토했어요", "output": "답"}}', "cp949")
    write(tmp_path, "d_number.json", "3")
    write(tmp_path, "e_good.json", good)
    write(tmp_path, "f_same.json", good)
    got = ingest_aihub.collect_pairs(tmp_path, Q_KEYS, A_KEYS, [], 10, set())
    assert got["pairs"] == [("강아지가 토했어요", "답")]
    assert got["bad_files"] == 3 and got["duplicate"] == 1 and got["existing"] == 0


def test_ingest_limit_and_batch_must_be_positive():
    with pytest.raises(argparse.ArgumentTypeError):
        ingest_aihub.positive_int("0")
    assert ingest_aihub.positive_int("3") == 3


def test_eval_reads_bom_csv_and_finds_typos(tmp_path):
    path = tmp_path / "cases.csv"
    path.write_text("id,dog,message,min_level,max_level,note\n"
                    "1,small,토했어요,관찰,주의,\n"
                    "2,big,토했어요,위험,주의,\n", encoding="utf-8-sig")
    cases = eval_consult.load_cases(path, set())
    assert [c["id"] for c in cases] == ["1", "2"]
    assert eval_consult.load_cases(path, {"99"}) == []
    problems = eval_consult.case_problems(cases)
    assert len(problems) == 2 and all(p.startswith("2번") for p in problems)


def _run_script(args, url):
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["DATABASE_URL"] = url
    env["PYTHONUTF8"] = "1"
    return subprocess.run([sys.executable, "-m", *args], env=env, capture_output=True, text=True,
                          cwd=os.path.dirname(os.path.dirname(__file__)), timeout=120)


@pytest.mark.parametrize("args", [["api.scripts.load_hospitals", "nothing.csv"], ["api.scripts.ingest_aihub", "nothing"]])
@pytest.mark.parametrize("url, words", [("", "DATABASE_URL이 없습니다"),
                                         ("postgresql://postgres:x@127.0.0.1:1/none", "연결하지 못했습니다")])
def test_scripts_explain_db_problems(args, url, words):
    """DB 주소가 없거나 틀리면 영어 오류 대신 안내를 보이고 끝납니다. (7차 점검)"""
    out = _run_script(args, url)
    assert out.returncode == 1
    assert words in out.stderr and "Traceback" not in out.stderr
    assert "x@" not in out.stderr  # 비밀번호 조각을 보여 주지 않음


def test_eval_stops_before_ai_without_postgres(monkeypatch, capsys, services):
    """메모리 저장소면 AI를 부르기 전에 멈춥니다. (첫 질문만 돌고 비용을 쓰던 문제)"""
    import sys

    from api import main

    monkeypatch.setattr(main, "get_services", lambda: services)
    monkeypatch.setattr(sys, "argv", ["eval_consult"])
    eval_consult.main()
    assert services.agent.calls == []
    assert "DATABASE_URL" in capsys.readouterr().out
