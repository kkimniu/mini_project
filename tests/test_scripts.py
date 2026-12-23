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
