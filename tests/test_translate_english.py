from __future__ import annotations

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import translate_english  # noqa: E402

RECORDS = [{"id": f"key{n}", "kind": "sentence", "text": text} for n, text in enumerate((
    "このアパートは、暑いばかりでなく音もうるさい。",
    "体が健康であればこそ、つらい仕事もやれるのだ。",
    "家族を愛すればこそ、自分が犠牲になることなどはおそれない。",
))]


def answer(number, record, english):
    return {"id": str(number), "begins": record["text"][:translate_english.ECHO_LENGTH], "english": english}


def test_an_answer_filed_under_its_neighbours_id_is_asked_again(monkeypatch, tmp_path):
    calls = []

    def run(prompt, _directory, _number):
        calls.append(prompt)
        if len(calls) == 1:
            # Id 1 gets record 0's answer and id 2 gets record 1's: plausible English, wrong records.
            return [answer(0, RECORDS[0], "zero"), answer(1, RECORDS[0], "zero"), answer(2, RECORDS[1], "one")]
        return [answer(0, RECORDS[1], "one"), answer(1, RECORDS[2], "two")]

    monkeypatch.setattr(translate_english, "run_claude", run)
    monkeypatch.setattr(translate_english.time, "sleep", lambda _seconds: None)
    done = translate_english.translate_batch(RECORDS, tmp_path, 0)
    assert done == {"key0": "zero", "key1": "one", "key2": "two"}
    assert len(calls) == 2 and RECORDS[0]["text"] not in calls[1]


def test_a_batch_that_stays_misplaced_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(translate_english, "run_claude", lambda *_: [answer(0, RECORDS[1], "one")])
    monkeypatch.setattr(translate_english.time, "sleep", lambda _seconds: None)
    with pytest.raises(RuntimeError, match="misplaced"):
        translate_english.translate_batch(RECORDS[:1], tmp_path, 0)


@pytest.mark.parametrize("text,begins,expected", [
    ("ＮあってのＮ", "ＮあってのＮ", True),
    ("Ｎ／Ｎａ\nＡ－ければこそ", "Ｎ／Ｎａ Ａ－ければこそ", True),
    ("体が健康であればこそ、つらい仕事もやれるのだ。", "体が健康であればこそ、つら", True),
    ("体が健康であればこそ、つらい仕事もやれるのだ。", "体が", False),
    ("体が健康であればこそ、つらい仕事もやれるのだ。", "すぐれた教師であればこそ", False),
    ("ＮあってのＮ", "", False),
    ("ＮあってのＮ", None, False),
])
def test_the_copy_must_identify_the_record(text, begins, expected):
    assert translate_english.answers_its_record(text, begins) is expected
