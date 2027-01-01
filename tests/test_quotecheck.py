import json
from pathlib import Path

import pytest

from quotecheck import Source, check, check_answer
from quotecheck.__main__ import main
from quotecheck.check import page_number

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


def test_an_inch_mark_does_not_hide_the_quote_after_it(source):
    r = check_answer('The 5" form is fine. It says "must report a claim within 60 days".', source)
    assert [x.verdict for x in r] == ["changed"]


@pytest.mark.parametrize("page, code", [(1, 0), ("1", 0), ("p. 1", 0), ("2", 1), ("unknown", 0), (None, 0)])
def test_a_page_written_as_text_works(tmp_path, page, code):
    (tmp_path / "a.json").write_text(json.dumps([{"quote": "must report a claim within 30 days", "page": page}]))
    assert main([str(tmp_path / "a.json"), "--source", str(EXAMPLE / "policy.txt")]) == code


@pytest.mark.parametrize("text", ["{bad", '{"claims": []}', '["just text"]'])
def test_json_of_the_wrong_shape_is_a_clear_error(tmp_path, capsys, text):
    (tmp_path / "a.json").write_text(text)
    assert main([str(tmp_path / "a.json"), "--source", str(EXAMPLE / "policy.txt")]) == 2 and "quotecheck:" in capsys.readouterr().err


def test_says_so_when_there_was_nothing_to_check(tmp_path, capsys):
    (tmp_path / "a.md").write_text("No quotes here."); assert main([str(tmp_path / "a.md"), "--source", str(EXAMPLE / "policy.txt")]) == 0
    assert "Nothing was checked" in capsys.readouterr().err


@pytest.mark.parametrize("said", ["can't", "can’t", "cannot", "can not"])
@pytest.mark.parametrize("written", ["can't", "cannot", "can not"])
def test_short_and_long_forms_of_not_are_the_same(said, written):
    s = Source(f"You {written} cancel the plan before it starts.")
    assert check(f"You {said} cancel the plan", s).ok and not check("You can cancel the plan", s).ok
    assert check("before it starts you won't cancel", s).ok is False


def test_hiding_a_short_form_of_not_is_still_caught():
    s = Source("The insurer won't pay a claim that was reported late.")
    assert not check("The insurer will ... pay a claim that was", s).ok and not check("pay a claim that was reported late", s).ok


@pytest.mark.parametrize("answer, verdicts", [
    ("The policy says:\n\n> A member must report a claim\n> within 60 days.\n", ["changed"]),
    ("> A member must report a claim within **30 days**. (page 1)\n> — Policy, page 1\n", ["found"]),
    ("> A member must report a claim within 30 days. (page 2)", ["wrong page"]),
    ('> It says "must report a claim within 60 days" here.', ["changed"]),
    ("> [!NOTE]\n", []),
    ("It says «must report a claim within 60 days».", ["changed"]),
    ("5 > 3 and nothing is quoted", []),
])
def test_block_quotes_and_angle_quotes_are_checked(source, answer, verdicts):
    assert [r.verdict for r in check_answer(answer, source)] == verdicts


@pytest.mark.parametrize("answer, verdicts", [
    ("It says 'must report a claim within 60 days'.", ["changed"]),
    ("It says ‘must report a claim within 60 days’.", ["changed"]),
    ("It says ‘must report a claim within 30 days’ (page 2).", ["wrong page"]),
    ("It says \"must report a claim 'within 30 days\" and 'late'.", ["found"]),
    ("The members' claims and the insurers' duties aren't quoted, and it's fine.", []),
    ('> A "plan member" must report a claim within 60 days.', ["changed"]),
])
def test_single_quotes_and_defined_terms_do_not_hide_a_quote(source, answer, verdicts):
    assert [r.verdict for r in check_answer(answer, source)] == verdicts


@pytest.mark.parametrize("pages, ok", [("pp. 1-2", True), ("pages 1–2", True), ("pages 1 and 2", True), ("pages 3-4", False), ("page 1", False)])
def test_a_range_of_pages(pages, ok):
    s = Source(["The plan starts in June.", "Coverage is limited to five members of a family."])
    assert check_answer(f'"limited to five members of a family" ({pages})', s)[0].ok is ok
    assert check("limited to five members of a family", s, page_number(pages)).ok is ok
    assert check("limited to five members of a family", s, pages).ok is ok          # as the README passes it, straight from the model


@pytest.mark.parametrize("quote", ["any claim is paid late", "in this policy limits your rights", "The insurer ... limits your rights"])
def test_nothing_and_hardly_count_as_not(quote):
    s = Source("Hardly any claim is paid late. The insurer agrees. Nothing in this policy limits your rights.")
    assert check(quote, s).verdict == "misleading cut"


def test_a_contrast_after_a_comma_is_a_note_not_a_failure():
    s = Source("The rate is 3.5% per year, not 4.5% per year. The rate is fixed not floating.")
    r = check("The rate is 3.5% per year", s)
    assert r.ok and "not 4.5" in r.differences[0]
    assert not check("The rate is 4.5% per year", s).ok


@pytest.mark.parametrize("said, written", [("rose by 12% in the year", "rose by 12 percent in the year"), ("rose by 12 per cent in the year", "rose by 12% in the year"),
                                           ("a payment of ₹5,000 is due", "a payment of Rs. 5,000 is due"), ("covered in the US and Canada", "covered in the U.S. and Canada")])
def test_two_ways_to_write_one_thing(said, written):
    assert check(said, Source(written)).ok and check(written, Source(said)).ok
    assert not check(said.replace("1", "7").replace("5", "7").replace("US", "UK"), Source(written)).ok


LIST = Source("The member shall:\n(a) notify the company of a new address; and\n(b) keep records for two years.\nThe insurer shall not:\n(a) refuse a claim for lateness; or\n(b) raise the premium mid-year.\nSection 12(3)(a) applies to all.")


def test_a_list_label_left_out_of_a_quote_is_harmless():
    assert check("The member shall: notify the company of a new address; and keep records for two years", LIST).ok
    assert check("The member shall: notify the company of a new address; and keep records for three years", LIST).verdict == "changed"
    assert not check("Section 12(3) applies to all", LIST).ok


def test_an_item_from_a_shall_not_list_is_a_misleading_cut():
    assert check("refuse a claim for lateness", LIST).verdict == "misleading cut"
    assert check("raise the premium mid-year", LIST).verdict == "misleading cut"
    assert check("keep records for two years", LIST).verdict == "found"
    assert check("The insurer shall not refuse a claim for lateness", LIST).ok
