from __future__ import annotations

import gzip
import hashlib
import io
import json
import pathlib
import sys
import urllib.error

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))

import generate_usage_notes as generator  # noqa: E402

from bugd import reproducible  # noqa: E402
from bugd import usage_notes as notes  # noqa: E402


def entry(expression: str, *contributions: dict, variants: tuple[str, ...] = ()) -> dict:
    return {"expression": expression, "variants": list(variants), "contributions": list(contributions)}


def point(source: str, ident: str, **fields: object) -> dict:
    base = {"source": source, "source_id": ident, "row_uid": f"{source}:{ident}", "expression": "",
            "meaning": None, "structure": None, "nuance": None, "nuance_ja": None,
            "explanation": None, "explanation_ja": None, "notes": None, "jlpt": None,
            "reading": None, "examples": [], "provenance": {}}
    base.update(fields)
    return base


def item_for(record_entry: dict) -> dict:
    record = notes.build_input(record_entry)
    return {"id": notes.entry_identity(record_entry), "headword": record_entry["expression"],
            "record": record, "digest": notes.input_hash(record)}


# --------------------------------------------------------------------------- output checks

@pytest.mark.parametrize("line", [
    "Marks the topic; が marks the subject, so は sets up what the sentence is about.",
    "Old written form of べきだ, now mostly in set phrases like 恐るべし.",
    "Literary and now only written; sentence-final ごとし, adverbial ごとく.",
])
def test_a_plain_english_line_passes(line):
    assert notes.validate_line(line) == (True, "")


@pytest.mark.parametrize("line,why", [
    ("", "empty"),
    ("Too short", "too short"),
    ("x" * 121, "too long"),
    ("Marks the topic\nand the subject of the sentence.", "more than one line"),
    ("Marks the topic <b>and</b> the subject of the sentence.", "HTML"),
    ("Marks the topic &amp; the subject of the sentence.", "HTML"),
    ("Marks the **topic** and the subject of the sentence.", "markdown"),
    ("- Marks the topic and the subject of the sentence.", "markdown"),
    ("This grammar is used to mark the topic of a sentence.", "filler opening"),
    ("It is used to mark the topic of a sentence in Japanese.", "filler opening"),
    ("Marks the topic of a sentence in Japanese。", "Japanese sentence"),
    ("はがをにでともからまでねよしかでも", "not English"),
    ("Marks the topic of a sentence はがをにでともからまでねよしかでもそしてきりほどまで", "too much Japanese"),
    ("Marks the topic and the subject of the sentence,", "unfinished"),
])
def test_bad_lines_are_rejected(line, why):
    ok, reason = notes.validate_line(line)
    assert not ok and reason == why


def test_surrounding_quotes_are_stripped_before_checking():
    assert notes.clean_line('  "Marks the topic of a sentence."  ') == "Marks the topic of a sentence."
    assert notes.validate_line('"Marks the topic of a sentence."') == (True, "")


# --------------------------------------------------------------------------- identity and input

def test_rows_sharing_a_headword_but_differing_in_sources_get_different_identities():
    first = entry("あたかも", point("hjgp", "11", meaning="as if"))
    second = entry("あたかも", point("dojg", "284", meaning="just as if"))
    assert notes.entry_identity(first) != notes.entry_identity(second)
    assert len(notes.entry_identity(first)) == 16


def test_identity_ignores_contribution_order_and_is_stable():
    a, b = point("hjgp", "1", meaning="x"), point("dojg", "2", meaning="y")
    assert notes.entry_identity(entry("は", a, b)) == notes.entry_identity(entry("は", b, a))


def test_input_carries_headword_reading_formation_meanings_and_examples():
    record = notes.build_input(entry(
        "はずだ",
        point("donna_toki", "1", meaning="must surely", structure="普通形＋はずだ", jlpt="N3",
              explanation="客観的な理由があって推量にかなり確信があるときに使う。",
              examples=[{"japanese": "彼は来るはずだ。", "english": "He should come.", "ai_generated": False}]),
        variants=("〜はずだ",),
    ))
    assert record["headword"] == "はずだ"
    assert record["forms"] == ["〜はずだ"]
    assert record["jlpt"] == ["N3"]
    source = record["sources"][0]
    assert source["source"] == "donna_toki"
    assert source["meaning"] == "must surely"
    assert source["structure"] == "普通形＋はずだ"
    assert "客観的な理由" in source["explanation"]
    assert source["example"] == {"ja": "彼は来るはずだ。", "en": "He should come."}


def test_input_strips_html_and_keeps_the_budget():
    long = "<div><b>Note:</b> " + "これはとても長い説明です。" * 200 + "</div>"
    record = notes.build_input(entry("は", point("dojg", "1", explanation=long)))
    text = notes.input_json(record)
    assert "<" not in text and "Note:" in text
    assert len(text) <= notes.INPUT_BUDGET + 200
    assert record["sources"][0]["explanation"].endswith("…")


def test_an_entry_without_source_text_has_no_sources():
    alias = entry("けいきにして", point("reading", "->けいきにして",
                                         provenance={"aliasOf": "を契機に"}))
    assert notes.build_input(alias)["sources"] == []
    assert not notes.has_source_text(alias)


def test_input_hash_changes_with_the_input():
    one = notes.build_input(entry("は", point("dojg", "1", meaning="topic")))
    two = notes.build_input(entry("は", point("dojg", "1", meaning="contrast")))
    assert notes.input_hash(one) != notes.input_hash(two)
    assert notes.input_hash(one) == notes.input_hash(notes.build_input(entry("は", point("dojg", "1", meaning="topic"))))


# --------------------------------------------------------------------------- cache

def test_cache_round_trips_and_reuses_only_matching_records(tmp_path):
    path = tmp_path / "usage.json"
    cache = notes.empty_cache()
    digest = "abc123"
    cache["entries"]["id1"] = notes.ok_record("は", digest, "Marks the topic of a sentence.")
    cache["entries"]["id2"] = notes.skipped_record("Hiragana", digest, notes.NOT_A_GRAMMAR_POINT)
    cache["entries"]["id3"] = notes.error_record("が", digest, "timeout")
    notes.save_cache(path, cache)
    loaded = notes.load_cache(path)
    assert loaded["entries"] == cache["entries"]
    assert notes.record_is_current(loaded["entries"]["id1"], digest)
    assert notes.record_is_current(loaded["entries"]["id2"], digest)
    assert not notes.record_is_current(loaded["entries"]["id3"], digest)
    assert not notes.record_is_current(loaded["entries"]["id1"], "other-hash")
    assert not notes.record_is_current(loaded["entries"]["id1"], digest, prompt_version=notes.PROMPT_VERSION + 1)
    assert notes.line_for(loaded["entries"], "id1") == "Marks the topic of a sentence."
    assert notes.line_for(loaded["entries"], "id2") is None
    assert notes.line_for(loaded["entries"], "missing") is None


def test_a_cache_from_an_older_prompt_starts_fresh(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text(json.dumps({"model": notes.MODEL, "promptVersion": 0, "entries": {"x": {"status": "ok"}}}))
    assert notes.load_cache(path)["entries"] == {}


# --------------------------------------------------------------------------- answers and batches

def test_an_answer_filed_under_its_neighbours_id_or_headword_is_rejected():
    item = item_for(entry("は", point("dojg", "1", meaning="topic")))
    good = {"id": item["id"], "headword": "は", "status": "ok",
            "line": "Marks the topic of a sentence, unlike が.", "reason": ""}
    assert generator.rejection_reason(item, good) == ""
    assert generator.rejection_reason(item, dict(good, id="other")) == "id mismatch"
    assert generator.rejection_reason(item, dict(good, headword="が")) == "headword mismatch"
    assert generator.rejection_reason(item, dict(good, line="This grammar is used to mark the topic.")) == "line: filler opening"
    assert generator.rejection_reason(item, {"id": item["id"], "headword": "は", "status": "skip",
                                             "line": "", "reason": "not-a-grammar-point"}) == ""
    assert generator.rejection_reason(item, {"id": item["id"], "headword": "は", "status": "skip",
                                             "line": "", "reason": "bored"}) == "skip reason: 'bored'"
    assert generator.rejection_reason(item, {"id": item["id"], "headword": "は", "status": "maybe"}) == "status: 'maybe'"


def test_a_batch_asks_again_with_feedback_and_records_errors(monkeypatch, tmp_path):
    first = item_for(entry("は", point("dojg", "1", meaning="topic")))
    second = item_for(entry("が", point("dojg", "2", meaning="subject")))
    calls = []

    def fake_call(items, key, feedback=None):
        calls.append(([item["id"] for item in items], feedback))
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
        if len(calls) == 1:
            # は is too long; が is missing; both are asked again with feedback.
            return ([{"id": first["id"], "headword": "は", "status": "ok", "line": "x" * 130, "reason": ""}],
                    usage, "deepseek-v4.1-flash-1214-uncensored")
        return ([{"id": first["id"], "headword": "は", "status": "ok",
                  "line": "Marks the topic of a sentence, unlike が.", "reason": ""},
                 {"id": second["id"], "headword": "が", "status": "skip", "line": "",
                  "reason": "no-nuance-in-sources"}],
                usage, "deepseek-v4.1-flash-1214-uncensored")

    monkeypatch.setattr(generator.time, "sleep", lambda _seconds: None)
    records, usage, served, rejected = generator.generate_batch([first, second], 0, "key", call=fake_call)
    assert records[first["id"]]["status"] == "ok"
    assert records[second["id"]]["status"] == "skipped"
    assert records[second["id"]]["reason"] == "no-nuance-in-sources"
    assert usage == {"calls": 2, "promptTokens": 20, "completionTokens": 10, "totalTokens": 30}
    assert served == ["deepseek-v4.1-flash-1214-uncensored"]
    assert len(calls) == 2 and calls[1][0] == [first["id"], second["id"]]
    assert {item["id"] for item in calls[1][1]} == {first["id"], second["id"]}
    assert any(entry["why"].startswith("line: too long") for entry in rejected)
    assert any("characters, limit 120" in entry["why"] for entry in rejected)


def test_entries_still_unanswered_after_retries_are_errors(monkeypatch):
    item = item_for(entry("は", point("dojg", "1", meaning="topic")))

    def fake_call(items, key, feedback=None):
        return ([], {"prompt_tokens": 1, "completion_tokens": 0, "total_tokens": 1},
                "deepseek-v4.1-flash-1214-uncensored")

    monkeypatch.setattr(generator.time, "sleep", lambda _seconds: None)
    records, usage, _served, _rejected = generator.generate_batch([item], 0, "key", call=fake_call)
    assert records[item["id"]]["status"] == "error"
    assert records[item["id"]]["error"] == "no valid answer after retries"
    assert usage["calls"] == generator.ANSWER_ATTEMPTS


def test_a_provider_refusal_stops_retrying(monkeypatch):
    item = item_for(entry("は", point("dojg", "1", meaning="topic")))

    def fake_call(items, key, feedback=None):
        raise generator.ApiError("HTTP 402: no credit", 402)

    monkeypatch.setattr(generator.time, "sleep", lambda _seconds: None)
    records, usage, _served, _rejected = generator.generate_batch([item], 0, "key", call=fake_call)
    assert records[item["id"]]["status"] == "error"
    assert "402" in records[item["id"]]["error"]
    assert usage["calls"] == 0


# --------------------------------------------------------------------------- HTTP layer

class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def test_post_chat_retries_429_and_5xx_then_succeeds():
    attempts = []
    sleeps = []

    def opener(request, timeout=None):
        attempts.append(json.loads(request.data))
        if len(attempts) == 1:
            raise urllib.error.HTTPError(request.full_url, 429, "slow down", {"Retry-After": "0"}, io.BytesIO(b""))
        if len(attempts) == 2:
            raise urllib.error.HTTPError(request.full_url, 503, "unavailable", {}, io.BytesIO(b""))
        return FakeResponse({"ok": True})

    result = generator.post_chat({"model": "m"}, "secret", opener=opener, sleep=sleeps.append)
    assert result == {"ok": True}
    assert len(attempts) == 3 and len(sleeps) == 2
    assert attempts[0]["model"] == "m"


def test_post_chat_does_not_retry_a_client_error():
    def opener(request, timeout=None):
        raise urllib.error.HTTPError(request.full_url, 401, "bad key", {}, io.BytesIO(b"nope"))

    with pytest.raises(generator.ApiError) as caught:
        generator.post_chat({"model": "m"}, "secret", opener=opener, sleep=lambda _s: None)
    assert caught.value.status == 401
    assert "secret" not in str(caught.value)


def test_call_api_checks_the_answering_model_and_counts_tokens():
    payload = {
        "model": "deepseek-v4.1-flash-1214-uncensored",
        "choices": [{"message": {"content": json.dumps({"notes": [{"id": "a"}]})}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }
    answers, usage, served = generator.call_api([{"id": "a"}], "key", opener=lambda *a, **k: FakeResponse(payload))
    assert answers == [{"id": "a"}]
    assert usage == {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
    assert served == "deepseek-v4.1-flash-1214-uncensored"

    wrong = dict(payload, model="some-other-model")
    with pytest.raises(generator.ApiError, match="some-other-model"):
        generator.call_api([{"id": "a"}], "key", opener=lambda *a, **k: FakeResponse(wrong))


def test_call_api_sends_feedback_when_retrying():
    payload = {"model": "deepseek-v4.1-flash", "choices": [{"message": {"content": '{"notes": []}'}}],
               "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
    seen = {}

    def opener(request, timeout=None):
        seen.update(json.loads(request.data))
        return FakeResponse(payload)

    generator.call_api([{"id": "a"}], "key", [{"id": "a", "headword": "は", "problem": "line: too long"}],
                       opener=opener)
    content = seen["messages"][1]["content"]
    assert "line: too long" in content and "Entries:" in content


# --------------------------------------------------------------------------- CLI

def test_main_generates_skips_and_reuses_cache(monkeypatch, tmp_path):
    corpus = {"sourceLabels": {}, "entries": [
        entry("は", point("dojg", "1", meaning="topic marker", explanation="Marks the topic of a sentence.")),
        entry("Hiragana", point("imabi", "2", explanation="This lesson is about hiragana.")),
        entry("を契機に", point("dojg", "3", meaning="as a chance to", explanation="Used for a turning point.")),
        entry("けいきにして", point("reading", "->けいきにして", provenance={"aliasOf": "を契機に"})),
    ]}
    corpus_path = tmp_path / "corpus.json"
    corpus_path.write_text(json.dumps(corpus, ensure_ascii=False))
    cache_path = tmp_path / "usage.json"
    report_path = tmp_path / "report.json"
    published_path = tmp_path / "usage-notes.json.gz"
    calls = []

    def fake_call(items, key, feedback=None):
        calls.append([item["id"] for item in items])
        answers = []
        for item in items:
            if item["headword"] == "Hiragana":
                answers.append({"id": item["id"], "headword": item["headword"], "status": "skip",
                                "line": "", "reason": "not-a-grammar-point"})
            else:
                answers.append({"id": item["id"], "headword": item["headword"], "status": "ok",
                                "line": f"Line for {item['headword']}, unlike its neighbour.", "reason": ""})
        return answers, {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60}, "deepseek-v4.1-flash"

    monkeypatch.setattr(generator, "call_api", fake_call)
    monkeypatch.setenv("COMPUTE_CHEAP_API_KEY", "test-key")
    args = ["--corpus", str(corpus_path), "--cache", str(cache_path), "--report", str(report_path),
            "--publish", str(published_path)]
    assert generator.main(args) == 0
    report = json.loads(report_path.read_text())
    assert report["counts"] == {"total": 4, "ok": 2, "inherited": 1, "skipped": 1, "error": 0,
                                "skipReasons": {"not-a-grammar-point": 1}}
    assert report["usageThisRun"]["totalTokens"] == 60
    assert len(calls) == 1 and len(calls[0]) == 3  # the alias entry never reaches the API
    cache = notes.load_cache(cache_path)
    assert notes.counts(cache["entries"])["ok"] == 2
    alias_id = notes.entry_identity(corpus["entries"][3])
    target_id = notes.entry_identity(corpus["entries"][2])
    alias_record = cache["entries"][alias_id]
    assert alias_record["status"] == "inherited"
    assert alias_record["line"] == "Line for を契機に, unlike its neighbour."
    assert alias_record["inheritedFrom"] == target_id
    # The published file carries the line, the model and the prompt version.
    published = json.loads(gzip.decompress(published_path.read_bytes()))
    assert published["model"] == notes.MODEL and published["promptVersion"] == notes.PROMPT_VERSION
    assert published["entries"][alias_id] == {"status": "inherited",
                                              "line": "Line for を契機に, unlike its neighbour.",
                                              "inheritedFrom": target_id}
    assert published["entries"][notes.entry_identity(corpus["entries"][1])] == {
        "status": "skipped", "reason": "not-a-grammar-point"}
    assert report["published"]["sha256"] == hashlib.sha256(published_path.read_bytes()).hexdigest()

    # A rerun reuses every record and calls the API zero times.
    assert generator.main(args) == 0
    assert len(calls) == 1
    assert json.loads(report_path.read_text())["reused"] == 4


def test_main_reasks_only_changed_entries(monkeypatch, tmp_path):
    corpus = {"sourceLabels": {}, "entries": [
        entry("は", point("dojg", "1", meaning="topic marker", explanation="Marks the topic of a sentence.")),
    ]}
    corpus_path = tmp_path / "corpus.json"
    corpus_path.write_text(json.dumps(corpus, ensure_ascii=False))
    cache_path = tmp_path / "usage.json"
    calls = []

    def fake_call(items, key, feedback=None):
        calls.append([item["id"] for item in items])
        return ([{"id": item["id"], "headword": item["headword"], "status": "ok",
                  "line": "Marks the topic of a sentence, unlike が.", "reason": ""} for item in items],
                {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}, "deepseek-v4.1-flash")

    monkeypatch.setattr(generator, "call_api", fake_call)
    monkeypatch.setenv("COMPUTE_CHEAP_API_KEY", "test-key")
    args = ["--corpus", str(corpus_path), "--cache", str(cache_path)]
    assert generator.main(args) == 0
    assert len(calls) == 1
    # The source text changed, so the input hash changed and the entry is asked again.
    corpus["entries"][0]["contributions"][0]["explanation"] = "Marks the topic and sets contrast."
    corpus_path.write_text(json.dumps(corpus, ensure_ascii=False))
    assert generator.main(args) == 0
    assert len(calls) == 2


def test_reask_drops_the_stored_answer_and_tells_the_model_what_was_wrong(monkeypatch, tmp_path):
    corpus = {"sourceLabels": {}, "entries": [
        entry("ごとし", point("dojg", "1", meaning="like", explanation="A literary form meaning like.")),
    ]}
    corpus_path = tmp_path / "corpus.json"
    corpus_path.write_text(json.dumps(corpus, ensure_ascii=False))
    cache_path = tmp_path / "usage.json"
    identity = notes.entry_identity(corpus["entries"][0])
    cache = notes.empty_cache()
    cache["entries"][identity] = notes.ok_record(
        "ごとし", notes.input_hash(notes.build_input(corpus["entries"][0])),
        "Literary and now only written; sentence-final ごとし, adverbial ごとく.")
    notes.save_cache(cache_path, cache)
    reask_path = tmp_path / "reask.json"
    reask_path.write_text(json.dumps({identity: "merely lists forms; say how it is used"}))
    seen = []

    def fake_call(items, key, feedback=None):
        seen.append(feedback)
        return ([{"id": item["id"], "headword": item["headword"], "status": "ok",
                  "line": "Literary and now only written, used to liken one thing to another.",
                  "reason": ""} for item in items],
                {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}, "deepseek-v4.1-flash")

    monkeypatch.setattr(generator, "call_api", fake_call)
    monkeypatch.setenv("COMPUTE_CHEAP_API_KEY", "test-key")
    args = ["--corpus", str(corpus_path), "--cache", str(cache_path), "--reask", str(reask_path)]
    assert generator.main(args) == 0
    assert len(seen) == 1 and seen[0][0]["problem"] == "merely lists forms; say how it is used"
    assert notes.load_cache(cache_path)["entries"][identity]["line"].startswith("Literary and now")


def test_a_full_run_prunes_records_not_in_the_corpus(monkeypatch, tmp_path):
    corpus = {"sourceLabels": {}, "entries": [
        entry("は", point("dojg", "1", meaning="topic marker", explanation="Marks the topic of a sentence.")),
    ]}
    corpus_path = tmp_path / "corpus.json"
    corpus_path.write_text(json.dumps(corpus, ensure_ascii=False))
    cache_path = tmp_path / "usage.json"
    cache = notes.empty_cache()
    cache["entries"]["stale0000000000"] = notes.ok_record("old", "h", "A line for an entry that was renamed.")
    notes.save_cache(cache_path, cache)
    monkeypatch.setattr(generator, "call_api", lambda items, key, feedback=None: (
        [{"id": item["id"], "headword": item["headword"], "status": "ok",
          "line": "Marks the topic of a sentence, unlike が.", "reason": ""} for item in items],
        {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}, "deepseek-v4.1-flash"))
    monkeypatch.setenv("COMPUTE_CHEAP_API_KEY", "test-key")
    assert generator.main(["--corpus", str(corpus_path), "--cache", str(cache_path)]) == 0
    assert "stale0000000000" not in notes.load_cache(cache_path)["entries"]


def test_select_entries_reports_unknown_headwords():
    entries = [{"expression": "は"}]
    assert generator.select_entries(entries, ["は"], None) == entries
    with pytest.raises(SystemExit, match="not in the dictionary"):
        generator.select_entries(entries, ["は", "が"], None)


def test_dry_run_prints_inputs_without_a_key(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("COMPUTE_CHEAP_API_KEY", raising=False)
    corpus = {"sourceLabels": {}, "entries": [
        entry("は", point("dojg", "1", meaning="topic marker")),
    ]}
    corpus_path = tmp_path / "corpus.json"
    corpus_path.write_text(json.dumps(corpus, ensure_ascii=False))
    assert generator.main(["--corpus", str(corpus_path), "--dry-run"]) == 0
    printed = json.loads(capsys.readouterr().out.strip())
    assert printed["headword"] == "は"
    assert printed["sources"][0]["meaning"] == "topic marker"


# --------------------------------------------------------------------------- aliases

def alias(expression: str, target: str, label: str = "文法") -> dict:
    return entry(expression, point("folded", f"->{expression}",
                                   provenance={"aliasOf": target, "entryShape": "alias-redirect",
                                               "sourceLabel": label}))


def test_an_alias_inherits_its_targets_line_and_records_where_it_came_from():
    target = entry("を契機に", point("dojg", "1", meaning="as a chance to", explanation="A turning point."))
    redirect = alias("けいきにして", "を契機に")
    records = {notes.entry_identity(target): notes.ok_record(
        "を契機に", notes.input_hash(notes.build_input(target)), "Marks the turning point something starts from.")}
    notes.resolve_inherited([target, redirect], records)
    record = records[notes.entry_identity(redirect)]
    assert record["status"] == "inherited"
    assert record["line"] == "Marks the turning point something starts from."
    assert record["inheritedFrom"] == notes.entry_identity(target)
    assert notes.line_for(records, notes.entry_identity(redirect)) == record["line"]


def test_an_alias_to_a_skipped_target_inherits_the_skip_reason():
    target = entry("Hiragana", point("imabi", "1", explanation="A lesson about hiragana."))
    redirect = alias("ひらがな", "Hiragana")
    records = {notes.entry_identity(target): notes.skipped_record(
        "Hiragana", notes.input_hash(notes.build_input(target)), notes.NOT_A_GRAMMAR_POINT)}
    notes.resolve_inherited([target, redirect], records)
    record = records[notes.entry_identity(redirect)]
    assert record["status"] == "skipped" and record["reason"] == notes.NOT_A_GRAMMAR_POINT
    assert record["inheritedFrom"] == notes.entry_identity(target)


def test_an_alias_to_a_missing_or_failed_target_is_an_error():
    redirect = alias("けいきにして", "を契機に")
    records: dict = {}
    notes.resolve_inherited([redirect], records)
    assert records[notes.entry_identity(redirect)]["status"] == "error"
    assert "not found" in records[notes.entry_identity(redirect)]["error"]

    target = entry("を契機に", point("dojg", "1", meaning="as a chance to"))
    records = {notes.entry_identity(target): notes.error_record(
        "を契機に", notes.input_hash(notes.build_input(target)), "HTTP 500")}
    notes.resolve_inherited([target, redirect], records)
    assert records[notes.entry_identity(redirect)]["status"] == "error"
    assert "no line yet" in records[notes.entry_identity(redirect)]["error"]


def test_an_alias_chain_settles_on_the_final_target():
    target = entry("を契機に", point("dojg", "1", meaning="as a chance to"))
    middle = alias("けいきとして", "を契機に")
    last = alias("けいきにして", "けいきとして")
    records = {notes.entry_identity(target): notes.ok_record(
        "を契機に", notes.input_hash(notes.build_input(target)), "Marks the turning point something starts from.")}
    notes.resolve_inherited([target, middle, last], records)
    assert records[notes.entry_identity(last)]["status"] == "inherited"
    assert records[notes.entry_identity(last)]["line"] == records[notes.entry_identity(target)]["line"]


def test_an_alias_to_a_headword_with_two_senses_picks_the_right_entry():
    first = entry("ごとき", point("edewakaru", "1", meaning="like"), variants=("〜ごとき",))
    second = entry("ごとき", point("aiueo", "2", meaning="like"), point("dojg", "3", meaning="like"),
                   variants=("〜ごとき", "ごとく", "ごとし"))
    # The alias's own spelling is a form of the second entry only.
    by_form = alias("ごとし", "ごとき")
    by_form["variants"] = []
    records = {notes.entry_identity(first): notes.ok_record(
        "ごとき", notes.input_hash(notes.build_input(first)), "First sense line for the pattern."),
        notes.entry_identity(second): notes.ok_record(
            "ごとき", notes.input_hash(notes.build_input(second)), "Second sense line for the pattern.")}
    notes.resolve_inherited([first, second, by_form], records)
    assert records[notes.entry_identity(by_form)]["inheritedFrom"] == notes.entry_identity(second)

    # No form match: the alias's source label picks the entry that holds it.
    labelled = alias("かのごとき", "ごとき", label="AIUEO JLPT Grammar")
    records[notes.entry_identity(first)] = notes.ok_record(
        "ごとき", notes.input_hash(notes.build_input(first)), "First sense line for the pattern.")
    second["contributions"][0]["provenance"] = {"sourceLabel": "AIUEO JLPT Grammar"}
    notes.resolve_inherited([first, second, labelled], records)
    assert records[notes.entry_identity(labelled)]["inheritedFrom"] == notes.entry_identity(second)

    # Neither: the entry with more source rows wins, and the choice is stable.
    plain = alias("ごときだ", "ごとき", label="unknown")
    notes.resolve_inherited([first, second, plain], records)
    assert records[notes.entry_identity(plain)]["inheritedFrom"] == notes.entry_identity(second)


# --------------------------------------------------------------------------- publication

def test_published_notes_are_reproducible_and_carry_the_model_and_prompt_version():
    cache = notes.empty_cache()
    cache["entries"]["b"] = notes.ok_record("は", "h1", "Marks the topic of a sentence, unlike が.")
    cache["entries"]["a"] = notes.inherited_record("けいきにして", "h2", "Marks the turning point.", "t")
    cache["entries"]["c"] = notes.skipped_record("Hiragana", "h3", notes.NOT_A_GRAMMAR_POINT)
    first = notes.published_bytes(cache)
    second = notes.published_bytes(json.loads(json.dumps(cache)))
    assert first == second
    assert first[4:8] == b"\x00\x00\x00\x00"  # fixed gzip mtime
    assert first[9] == 0xFF  # fixed gzip OS byte, whatever zlib writes
    data = json.loads(gzip.decompress(first))
    assert data["model"] == notes.MODEL and data["promptVersion"] == notes.PROMPT_VERSION
    assert list(data["entries"]) == ["a", "b", "c"]
    assert data["entries"]["a"] == {"status": "inherited", "line": "Marks the turning point.",
                                    "inheritedFrom": "t"}
    assert data["entries"]["c"] == {"status": "skipped", "reason": notes.NOT_A_GRAMMAR_POINT}


def test_publishing_refuses_an_unfinished_cache(tmp_path):
    cache = notes.empty_cache()
    cache["entries"]["a"] = notes.error_record("は", "h1", "HTTP 500")
    with pytest.raises(ValueError, match="no answer"):
        notes.write_published(tmp_path / "usage-notes.json.gz", cache)
    assert not (tmp_path / "usage-notes.json.gz").exists()


def test_gzip_bytes_pins_the_os_byte():
    """The same content gives the same bytes whatever OS byte the linked zlib writes."""
    raw = reproducible.gzip_bytes(b"hello")
    assert raw[9] == reproducible.GZIP_OS_UNKNOWN
    assert gzip.decompress(raw) == b"hello"
    unix = reproducible.gzip_bytes(b"hello", os_byte=reproducible.GZIP_OS_UNIX)
    assert unix[9] == reproducible.GZIP_OS_UNIX
    assert unix[10:] == raw[10:]


def test_snapshot_gzip_writers_use_the_pinned_helper():
    """No snapshot writer leaves the gzip OS byte to the linked zlib."""
    for relative in ("src/bugd/usage_notes.py", "scripts/publish_snapshot.py"):
        source = (pathlib.Path(__file__).resolve().parents[1] / relative).read_text()
        assert "gzip.compress(" not in source, relative
        assert "reproducible.gzip_bytes(" in source, relative


def test_write_published_returns_the_digest_and_size(tmp_path):
    cache = notes.empty_cache()
    cache["entries"]["a"] = notes.ok_record("は", "h1", "Marks the topic of a sentence, unlike が.")
    path = tmp_path / "usage-notes.json.gz"
    digest, size = notes.write_published(path, cache)
    raw = path.read_bytes()
    assert digest == hashlib.sha256(raw).hexdigest() and size == len(raw)
    assert not path.with_suffix(".gz.tmp").exists()
