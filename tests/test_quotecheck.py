import json
from pathlib import Path

import pytest

from quotecheck import Source, check, check_answer
from quotecheck.__main__ import main

EXAMPLE = Path(__file__).parent.parent / "example"
PAGES = ["Policy 7\nA member must report a claim within 30 days. The insurer shall not refuse a claim solely because it was re-\nported late, unless the delay caused harm.\nPage 1",
         "Policy 7\nThe ﬁrst $1,500 of each claim is paid by the member. Response must be under 10² ms.\nLosses above -5% are shared.\nPage 2",
         "Policy 7\nCover ends when the policy\nPage 3", "Policy 7\nis cancelled in writing.\nPage 4"]


@pytest.fixture(scope="module")
def source(): return Source(PAGES)


@pytest.mark.parametrize("quote, verdict", [
    ("A member must report a claim within 30 days.", "found"),
    ("a member must report a claim within 30 days", "found"),
    ("because it was reported late", "found"),                                    # split across two lines in the source
    ("The first $1500 of each claim is paid by the member", "found"),             # ligature, and a comma in the number
    ("Cover ends when the policy is cancelled in writing", "found"),              # runs over a page break
    ("[T]he insurer shall not refuse a claim", "found"),
    ("The insurer shall not refuse a claim ... unless the delay caused harm", "shortened"),
    ("must report a claim within 60 days", "changed"),
    ("A member may report a claim within 30 days", "changed"),
    ("The insurer shall refuse a claim solely because it was reported late", "changed"),
    ("Response must be under 102 ms", "changed"),                                 # 10 squared isn't 102
    ("Losses above 5% are shared", "changed"),                                    # lost its minus sign
    ("The first ₹1,500 of each claim is paid by the member", "changed"),          # different currency
    ("The insurer shall … refuse a claim solely because", "misleading cut"),
    ("refuse a claim solely because it was reported late", "misleading cut"),     # starts right after "not"
    ("A member must report a claim within 30 days. The insurer shall", "misleading cut"),      # stops right before it
    ("Members can appeal to the ombudsman at any time", "not in source"),
    ("30 days", "too short"),
    ("", "too short"),
])
def test_verdicts(source, quote, verdict): assert check(quote, source).verdict == verdict


def test_says_what_changed(source):
    assert check("must report a claim within 60 days", source).differences == ['number: quote says "60", source says "30"']
    assert check("The insurer shall refuse a claim solely because it was reported late", source).differences == ['negative: quote leaves out "not"']


def test_warns_when_the_sentence_carries_on_with_a_condition(source):
    r = check("shall not refuse a claim solely because it was reported late", source)
    assert r.ok and r.differences[0].startswith('note: the sentence goes on "unless the delay caused harm')


def test_pages(source):
    assert check("The first $1,500 of each claim is paid", source, page=2).ok
    wrong = check("The first $1,500 of each claim is paid", source, page=1); assert (wrong.verdict, wrong.page) == ("wrong page", 2)
    assert check("Cover ends when the policy is cancelled in writing", source, page=4).ok            # either side of the break is fine


def test_picks_the_right_copy_when_a_sentence_repeats():
    s = Source(["Keep records for five years after closing.", "Nothing here.", "Keep records for five years after closing."])
    assert check("Keep records for five years after closing", s, page=3).page == 3


def test_ellipsis_cannot_jump_across_the_document():
    s = Source("The bank must check every customer. " + "Other rules apply here too. " * 40 + "It may close the account.")
    assert not check("The bank must check every customer ... close the account", s).ok


def test_finds_quotes_in_an_answer(source):
    r = check_answer('It says “A member must report a claim within 30 days” (page 1), and "shall refuse a claim solely because" too. A "claim" is a word.', source)
    assert [x.ok for x in r] == [True, False]


def test_example():
    r = check_answer((EXAMPLE / "answer.md").read_text(), Source.from_file(EXAMPLE / "policy.txt"))
    assert [x.verdict for x in r] == ["changed", "found", "misleading cut", "wrong page", "not in source"]


def test_keeps_only_claims_that_pass(tmp_path, capsys):
    claims = [{"claim": "30 days to report", "quote": "must report a claim within 30 days", "page": 1}, {"claim": "60 days", "quote": "must report a claim within 60 days"}, {"claim": "no quote", "quote": None}]
    (tmp_path / "a.json").write_text(json.dumps(claims)); code = main([str(tmp_path / "a.json"), "--source", str(EXAMPLE / "policy.txt"), "--keep", str(tmp_path / "good.json")])
    assert code == 1 and [c["claim"] for c in json.loads((tmp_path / "good.json").read_text())] == ["30 days to report"]


def test_an_empty_source_is_an_error_not_a_pass(tmp_path):
    (tmp_path / "scan.txt").write_text("  \n"); assert main([str(EXAMPLE / "answer.md"), "--source", str(tmp_path / "scan.txt")]) == 2
