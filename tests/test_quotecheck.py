import re
import json
from pathlib import Path

import pytest

from quoteproof import Source, check, check_answer
from quoteproof.__main__ import main
from quoteproof.check import page_number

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
    assert main([str(tmp_path / "a.json"), "--source", str(EXAMPLE / "policy.txt")]) == 2 and "quoteproof:" in capsys.readouterr().err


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


@pytest.mark.parametrize("quote, source", [
    ("Cover is limited to $5", "Cover is limited to $5 million per year."), ("The rate of tax is 30", "The rate of tax is 30% of income."),
    ("Cover is up to Rs 5 ... for a family", "Cover is up to Rs 5 lakh for a family."), ("refundable once the cover starts", "The fee is non–refundable once the cover starts."),
])
def test_a_quote_that_stops_inside_an_amount_is_a_misleading_cut(quote, source):
    assert check(quote, Source(source)).verdict == "misleading cut"


def test_an_amount_quoted_whole_is_fine():
    s = Source("Cover is limited to $5 million per year. The rate of tax is 30% of income. Report it within 30 days.")
    assert check("Cover is limited to $5 million", s).ok and check("The rate of tax is 30%", s).ok and check("Report it within 30", s).ok


@pytest.mark.parametrize("quote, source, note", [
    ("claim will be paid after March", "No such claim will be paid after March.", "No such"),
    ("refuse a claim reported late", "The insurer will not in any event refuse a claim reported late.", "not in any event"),
    ("The insurer will pay the claim", "The insurer will pay the claim only if it is reported in time.", "only if"),
    ("The insurer will pay the claim", "The insurer will pay the claim subject to Schedule 2.", "subject to"),
    ("The insurer may ... pay a claim twice", "The insurer may, only in rare cases, pay a claim twice.", "only"),
])
def test_what_the_quote_leaves_out_of_its_sentence_is_a_note(quote, source, note):
    r = check(quote, Source(source))
    assert r.ok and len(r.differences) == 1 and note in r.differences[0]


def test_no_note_for_a_not_in_another_part_of_the_sentence():
    notes = check("the insurer may end the cover", Source("If the member does not pay, the insurer may end the cover.")).differences
    assert notes == ['note: the sentence starts "If the member does not pay"']      # the condition is shown, but nothing says "not" applies to the quote
    assert check("the insurer may end the cover", Source("As the member does not pay, the insurer may end the cover.")).differences == []


def test_words_that_appear_twice_are_honest_if_one_place_is():
    s = Source("We do not pay a claim for theft abroad. In Europe we pay a claim for theft abroad.")
    assert check("pay a claim for theft abroad", s).ok
    assert not check("pay a claim for theft abroad", Source("We do not pay a claim for theft abroad.")).ok


@pytest.mark.parametrize("said", ["thirty days", "30 days", "thirty (30) days", "30 (thirty) days"])
@pytest.mark.parametrize("written", ["thirty days", "30 days", "thirty (30) days"])
def test_numbers_in_words_and_digits_are_the_same(said, written):
    s = Source(f"Report the claim within {written} of the event.")
    assert check(f"Report the claim within {said} of the event", s).ok
    assert check("Report the claim within sixty days of the event", s).differences == ['number: quote says "60", source says "30"']


def test_hyphenated_numbers_and_a_number_that_contradicts_itself():
    assert check("Pay in 25 days from now", Source("Pay in twenty-five days from now.")).ok
    assert not check("Pay in thirty days from now", Source("Pay in thirty (60) days from now.")).ok


@pytest.mark.parametrize("answer", [
    'It says "a claim within 30 days" (policy.pdf, page 2).', 'It says "a claim within 30 days" [Section 4, p. 2].',
    'It says **"a claim within 30 days"** (page 2).', 'On page 2: "a claim within 30 days".', 'Page 2 says "a claim within 30 days".'])
def test_the_page_is_read_however_it_is_written(answer):
    s = Source(["Report a claim within 30 days.", "Nothing else is here."])
    assert check_answer(answer, s)[0].verdict == "wrong page" and check_answer(answer.replace("age 2", "age 1").replace("p. 2", "p. 1"), s)[0].ok


def test_a_page_in_the_next_sentence_belongs_to_the_next_quote():
    s = Source(["Report a claim within 30 days.", "Keep records for five years after closing."])
    assert all(r.ok for r in check_answer('It says "a claim within 30 days". Page 2 says "Keep records for five years".', s))


def test_straight_quotes_inside_curly_ones_do_not_hide_the_quote(source):
    assert [r.verdict for r in check_answer('It says “A "plan member" must report a claim within 60 days”.', source)] == ["changed"]


def test_files_that_are_not_utf8(tmp_path, capsys):
    (tmp_path / "old.txt").write_bytes("The insurer’s duty is to pay within 30 days.".encode("cp1252")); assert check("insurer's duty is to pay", Source.from_file(tmp_path / "old.txt")).ok
    (tmp_path / "a.json").write_bytes(b'\xef\xbb\xbf[{"quote": "must report a claim within 30 days"}]'); assert main([str(tmp_path / "a.json"), "--source", str(EXAMPLE / "policy.txt")]) == 0
    (tmp_path / "word.docx").write_bytes(b"PK\x03\x04\x00\x00"); (tmp_path / "bad.pdf").write_bytes(b"junk")
    for name in ("word.docx", "bad.pdf"): assert main([str(EXAMPLE / "answer.md"), "--source", str(tmp_path / name)]) == 2 and name in capsys.readouterr().err


BULLETS = Source("We will not pay for:\n• war or invasion\n• theft from unlocked\n  cars at night\nWhat we will pay for\n• theft from a locked garage\n• medical costs while abroad\nThe insurer shall not:\n- refuse a claim for lateness\n- raise the premium mid-year\nExclusions:\n* damage caused by pets indoors")


@pytest.mark.parametrize("quote, verdict, note", [
    ("theft from unlocked cars at night", "found", "We will not pay for"), ("damage caused by pets indoors", "found", "Exclusions"),
    ("theft from a locked garage", "found", ""), ("medical costs while abroad", "found", ""), ("raise the premium mid-year", "misleading cut", "shall not")])
def test_an_item_from_a_bullet_list_keeps_its_heading(quote, verdict, note):
    r = check(quote, BULLETS); assert r.verdict == verdict and (note in r.differences[0] if note else not r.differences)


def test_one_bullet_does_not_colour_the_next():
    s = Source("Your options\n• no claims were made this year\n• cancel the cover by post\n• not available to new members")
    r = check("cancel the cover by post", s); assert r.ok and not r.differences


@pytest.mark.parametrize("said, written", [("the policyholder must pay", "the policy holder must pay"), ("the policy holder must pay", "the policy-holder must pay"), ("the three at- tributes of a plan", "the three attributes of a plan"),
                                           ("the company and its agents", "the company & its agents"), ("paid within 30 days of receipt", "paid within 30 days² of receipt"), ("charged at 1/2 the base rate", "charged at ½ the base rate")])
def test_harmless_differences_in_spelling_and_layout(said, written):
    assert check(said, Source(written)).ok


@pytest.mark.parametrize("said, written", [("pay within 1-3 of the time", "pay within 1/3 of the time"), ("an area of 20 km here", "an area of 20 km² here"), ("a not able result was seen", "a notable result was seen"), ("pay 1 5 days after that", "pay 15 days after that")])
def test_differences_that_change_the_meaning_still_fail(said, written):
    assert not check(said, Source(written)).ok


@pytest.mark.parametrize("text, quote", [
    ("Interest of .5% per month is charged.", "Interest of 5% per month is charged"),
    ("Report within one hundred and eighty days of the loss.", "eighty days of the loss"),
    ("The limit is two hundred fifty thousand dollars per person.", "fifty thousand dollars per person"),
    ("The limit is one thousand two hundred dollars per person.", "two hundred dollars per person"),
    ("The insurer is rated A+ by the agency.", "The insurer is rated A by the agency"),
    ("The waiting period is 30-60 days after joining.", "The waiting period is 30"),
    ("The waiting period is 30 to 60 days after joining.", "60 days after joining"),
    ("The excess is $5 to $10 for each visit.", "The excess is $5"),
    ("The insurer will pay hospital bills. The member must pay dental bills.", "The insurer will pay ... dental bills"),
    ("The insurer will pay hospital bills. The member must pay dental bills.", "The insurer will pay hospital bills ... must pay dental bills"),
])
def test_part_of_an_amount_or_two_sentences_joined_fails(text, quote): assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("Report within one hundred and eighty days of the loss.", "Report within 180 days of the loss"),
    ("Report within one hundred eighty (180) days of the loss.", "Report within 180 days of the loss"),
    ("Report within one hundred and thirty-one days of the loss.", "Report within 131 days of the loss"),
    ("It pays between one hundred and two hundred dollars a day.", "It pays between 100 and 200 dollars a day"),
    ("Interest of 0.5% per month is charged.", "Interest of .5% per month is charged"),
    ("The insurer shall pay: (a) Hospital bills. (b) Dental bills.", "The insurer shall pay ... dental bills"),
    ("Claims must be in writing. They must be signed. The insurer may ask for proof.", "Claims must be in writing ... The insurer may ask for proof"),
    ("Claims must be in writing. If they are late, the insurer may ask why.", "Claims must be in writing. ... the insurer may ask why"),
    ("The insurer, e.g. Acme or its agent, may ask for proof.", "The insurer ... may ask for proof"),
    ("See Mr. Smith in the claims office. The fee is small.", "See Mr. Smith in the claims office"),
])
def test_honest_numbers_and_gaps_pass(text, quote): assert check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote, note", [
    ("The insurer shall not, in any event, pay for loss caused by war.", "pay for loss caused by war", "not, in any event"),
    ("If the member is over 65, the insurer will pay half of the claim.", "the insurer will pay half of the claim", "If the member is over 65"),
    ("Unless you tell us first, we will cover your stay abroad.", "we will cover your stay abroad", "Unless you tell us first"),
    ("The insurer pays all medical costs other than dental care.", "The insurer pays all medical costs", "other than dental care"),
    ("Cover applies to all family members but not to pets.", "Cover applies to all family members", "but not to pets"),
    ("The insurer pays the full cost up to $500.", "The insurer pays the full cost", "up to $500"),
])
def test_more_dropped_conditions_are_shown(text, quote, note):
    c = check(quote, Source(text)); assert c.ok and any(note in d for d in c.differences)


EXCLUSIONS = ("We will not pay for:\n1. Treatment taken outside India, unless agreed in writing.\n2. Cosmetic surgery.\n3. War, invasion or nuclear risks.\n"
              "4.1 Cancellation\nYou may cancel at any time.\nWe will pay for:\n- Ambulance costs.\n- Hospital bills.\n")


@pytest.mark.parametrize("quote", [
    "We will not pay for cosmetic surgery", "We will not pay for: 2. Cosmetic surgery.", "We will not pay for ... cosmetic surgery",
    "We will not pay for: War, invasion or nuclear risks", "We will pay for hospital bills"])
def test_a_list_heading_with_one_of_its_items_is_honest(quote): assert check(quote, Source(EXCLUSIONS)).verdict == "shortened"


@pytest.mark.parametrize("quote", [
    "We will pay for cosmetic surgery", "We will not pay for hospital bills", "We will not pay for cancellation", "We will pay for war, invasion or nuclear risks",
    "We will pay for ... cosmetic surgery", "not pay for hospital bills"])
def test_a_list_heading_with_an_item_from_another_list_fails(quote): assert not check(quote, Source(EXCLUSIONS)).ok


def test_the_page_still_counts_for_a_list_item():
    source = Source(["Cover starts on arrival and ends on return.", EXCLUSIONS])
    assert check("We will not pay for cosmetic surgery", source, page=2).ok and check("We will not pay for cosmetic surgery", source, page=1).verdict == "wrong page"


@pytest.mark.parametrize("quote, note", [
    ("1. Treatment taken outside India", "We will not pay for"),                      # the quote includes the item's own number
    ("We will not pay for treatment taken outside India", "unless agreed")])
def test_a_list_item_keeps_its_warnings(quote, note): assert any(note in d for d in check(quote, Source(EXCLUSIONS)).differences)


def test_more_words_that_change_a_limit_are_shown():
    assert "or above" in check("It applies to persons aged 61 years", Source("It applies to persons aged 61 years or above.")).differences[0]
    text = "We refund 75% if you cancel within one month, 50% within three months."
    assert "50" in check("We refund 75% if you cancel within ... three months", Source(text)).differences[0]


@pytest.mark.parametrize("text, quote", [
    ("The insurer will pay $5m for each claim made.", "The insurer will pay $5"),
    ("The insurer will pay £20k for each claim made.", "The insurer will pay £20"),
    ("The insurer will pay ₹20 cr for each claim made.", "The insurer will pay ₹20"),
    ("The plan covers up to 20k members a year.", "The plan covers up to 20"),
    ("The insurer will pay $5bn for each claim made.", "The insurer will pay $5m for each claim made")])
def test_part_of_a_short_amount_fails(text, quote): assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("The insurer will pay $5m for each claim made.", "The insurer will pay $5 million for each claim made"),
    ("Cover is limited to Rs 20 lakhs a year.", "Cover is limited to ₹20 lac a year"),
    ("The pipe must be 5 m long at least.", "The pipe must be 5 m long")])
def test_short_amounts_match_the_long_form(text, quote): assert check(quote, Source(text)).ok


CLAUSES = "1.1 We will pay for emergency treatment abroad.\n1.2 We will pay for a hotel room after a delay.\n1.3 Costs before admission are covered for 30 days.\n"


def test_dots_cannot_join_two_numbered_clauses():
    assert check("We will pay for emergency treatment ... are covered for 30 days", Source(CLAUSES)).verdict == "misleading cut"
    assert check("We will pay for emergency treatment abroad ... We will pay for a hotel room", Source(CLAUSES)).ok


WRONG = "Cover ends when the policy is cancelled"      # it's on page 3


@pytest.mark.parametrize("answer", [
    f'"{WRONG}" — page 1', f'"{WRONG}" [p1]', f'"{WRONG}"\n(page 1)', f'According to page 1, "{WRONG}"', f'Page 1 of the policy says "{WRONG}"', f'On page 1, the policy states: "{WRONG}"',
    f'| Claim | Quote | Page |\n|---|---|---|\n| other | "nothing" | 3 |\n| end | "{WRONG}" | 1 |'])
def test_more_ways_to_give_a_page_are_read(answer, source):
    c, = check_answer(answer, source); assert c.verdict == "wrong page"


@pytest.mark.parametrize("answer", [
    f'"A member must report a claim within 30 days" (page 1), "{WRONG}"',            # page 1 belongs to the quote before
    f'Unlike page 1, page 3 says "{WRONG}"',
    f'Page 1 is about claims. The policy says "{WRONG}"',
    f'| Quote | Claim |\n|---|---|\n| "{WRONG}" | 1 |'])
def test_a_page_about_something_else_is_not_used(answer, source): assert all(c.ok for c in check_answer(answer, source))


@pytest.mark.parametrize("answer", [
    "„A member must report a claim within 60 days“", "&quot;A member must report a claim within 60 days&quot;",
    "1. > A member must report a claim within 60 days", "- > A member must report a claim within 60 days\n- > other"])
def test_more_quote_marks_are_checked(answer, source): assert check_answer(answer, source)[0].verdict == "changed"


@pytest.mark.parametrize("text, quote", [
    ("The limit per claim is 1 000 000 euros.", "The limit per claim is 1"), ("The limit per claim is 50\u00a0000 euros.", "The limit per claim is 50"),
    ("You must be between 18 and 65 years old.", "You must be between 18"), ("The fee is between $20 and $60 a month.", "The fee is between $20")])
def test_part_of_a_spaced_number_or_a_range_fails(text, quote): assert check(quote, Source(text)).verdict == "misleading cut"


@pytest.mark.parametrize("text, quote, note", [
    ("The insurer is prohibited from sharing your medical data.", "The insurer is ... sharing your medical data", "prohibited"),
    ("The insurer refuses to cover losses caused by war or riot.", "The insurer ... cover losses caused by war", "refuses"),
    ("Cover includes theft and excludes loss by negligence.", "Cover includes ... loss by negligence", "excludes"),
    ("The insurer is exempt from paying claims made after expiry.", "paying claims made after expiry", "exempt from"),
    ("It is false that the insurer covers flood damage.", "the insurer covers flood damage", "false that"),
    ("The deductible is Rs 5,000 or 10% of the claim, whichever is higher.", "The deductible is Rs 5,000", "or 10%")])
def test_words_that_turn_the_meaning_round_are_shown(text, quote, note):
    c = check(quote, Source(text)); assert c.ok and any(note in d for d in c.differences)


@pytest.mark.parametrize("text, quote", [
    ("Section 12 300 people attended the hearing.", "attended the hearing. Section 12"), ("See page 12 300 members were covered.", "See page 12 300 members"),
    ("Travel between cities is covered up to 500 km.", "Travel between cities is covered")])
def test_ordinary_numbers_next_to_each_other_are_left_alone(text, quote): assert check(quote, Source(text)).verdict != "misleading cut"


@pytest.mark.parametrize("answer", [
    f'"{WRONG}" (Page: 1)', f'"{WRONG}" (pg 1)', f'"{WRONG}" (page no. 1)', f'Quote: "{WRONG}"\nPage: 1', f'- **Quote:** "{WRONG}"\n- **Page:** 1', f'The policy says "{WRONG} (page 1)".', f'"{WRONG} [p. 1]"'])
def test_a_page_in_a_label_or_inside_the_quote_is_read(answer, source):
    c, = check_answer(answer, source); assert c.verdict == "wrong page"
    c, = check_answer(re.sub(r"1(?=\W*$)", str(c.page), answer), source); assert c.ok


def test_a_page_that_is_part_of_the_source_stays_in_the_quote():
    c, = check_answer('"The full list of limits is set out (page 9)"', Source("The full list of limits is set out (page 9).")); assert c.verdict == "found"


@pytest.mark.parametrize("answer", ["``A member must report a claim within 60 days''", "‹A member must report a claim within 60 days›", "<blockquote>A member must report a claim within 60 days</blockquote>", "<q>A member must report a claim within 60 days</q>"])
def test_latex_html_and_angle_quotes_are_checked(answer, source): assert [c.verdict for c in check_answer(answer, source)] == ["changed"]


@pytest.mark.parametrize("text, quote", [
    ("The member shall pay no fee for appeals.", "The member shall pay"), ("The insurer will pay nothing for late claims.", "The insurer will pay"), ("Smoking is permitted in no part of the building.", "Smoking is permitted in")])
def test_stopping_right_before_no_fails(text, quote): assert check(quote, Source(text)).verdict == "misleading cut"


@pytest.mark.parametrize("more", [
    " after a waiting period of 12 months.", " for up to 90 days.", " when the premium is paid.", " once the deductible is met.", ", less the deductible.", " to a maximum of $500.", " (excluding room rent).",
    ", however room rent is not covered.", "; however, room rent is not covered.", ". However, room rent is not covered.", " at its sole discretion.", ", save as set out in section 5."])
def test_more_conditions_after_a_quote_are_shown(more):
    c = check("The insurer will pay hospital bills", Source("The insurer will pay hospital bills" + more)); assert c.ok and "note:" in c.differences[0]


@pytest.mark.parametrize("more", [" and dental bills.", ". Claims are paid monthly.", "\nNo claims bonus\nThe bonus is 5%.", "\nWhen to claim\nClaim within 30 days."])
def test_what_follows_is_not_always_a_condition(more):
    c = check("The insurer will pay hospital bills", Source("The insurer will pay hospital bills" + more)); assert c.ok and not c.differences


def test_unable_and_fails_are_shown():
    for text in ("The insurer is unable to pay hospital bills abroad.", "The insurer fails to pay hospital bills abroad."):
        c = check("pay hospital bills abroad", Source(text)); assert c.ok and "just before" in c.differences[0]


def test_a_writers_own_remark_and_zero_cents_do_not_fail_an_honest_quote():
    assert check("The fee is $5,000 a year [emphasis added]", Source("The fee is $5,000.00 a year.")).ok
    assert not check("The fee is $5,000 a year", Source("The fee is $5,000.50 a year.")).ok


@pytest.mark.parametrize("text, quote, lost", [
    ("The insurer shall pay at least $500 for each claim.", "The insurer shall pay ... $500 for each claim", "at least"),
    ("The insurer will pay half of all hospital bills.", "The insurer will pay ... all hospital bills", "half"),
    ("A refund is due within 30 business days of cancellation.", "A refund is due within 30 ... days of cancellation", "business"),
    ("All claims, save those for theft, will be settled in 30 days.", "All claims ... will be settled in 30 days", "save those"),
    ("Coverage is limited to emergencies and is void if fraud is found.", "Coverage is ... void if fraud is found", "limited to"),
    ("The insurer normally pays for surgery abroad.", "The insurer ... pays for surgery abroad", "normally")])
def test_a_limit_behind_dots_is_shown(text, quote, lost):
    c = check(quote, Source(text)); assert c.ok and any(f'"{lost}"' in d for d in c.differences)


@pytest.mark.parametrize("text, quote", [
    ("Notice must be given by 5:30 pm on the day.", "Notice must be given by 5"), ("Notice must be given by 5:30 pm on the day.", "30 pm on the day"),
    ("Mix the syrup and water at 1:10 each day.", "Mix the syrup and water at 1")])
def test_half_a_time_or_ratio_fails(text, quote): assert check(quote, Source(text)).verdict == "misleading cut"


@pytest.mark.parametrize("text, quote", [
    ("The dose is 5 mg per kg each day.", "The daily dose is 5"), ("The daily dose is 5mg for each child.", "The daily dose is 5"), ("The waiting period is 24 months for cataract.", "The waiting period is 24"),
    ("Claims close at 5 pm each day.", "Claims close at 5")])
def test_a_number_without_its_unit_is_shown(text, quote):
    c = check(quote, Source(text.replace("The dose", "The daily dose"))); assert c.ok and "goes on" in c.differences[0]


def test_a_minus_grade_is_not_the_plain_grade():
    text = "Grade B- or better is required. A rating of BBB- is the lowest we accept."
    assert check("Grade B or better is required", Source(text)).verdict == "changed"
    assert check("A rating of BBB is the lowest we accept", Source(text)).verdict == "changed"
    assert check("Grade B- or better is required", Source(text)).verdict == "found"
    assert check("Part A Scope of this cover", Source("Part A- Scope of this cover")).ok
    assert check("Class A and B-type hospitals are covered", Source("Class A- and B-type hospitals are covered")).ok


@pytest.mark.parametrize("text, quote", [
    ("Claims must be filed by 31st March 2027 at the latest.", "Claims must be filed by 31 March 2027"), ("Claims must be filed by March 31, 2027 at the latest.", "Claims must be filed by March 31st, 2027"),
    ("It starts on the 1st of April each year.", "It starts on the 1 of April each year"),
    ("The sum insured is Rs. 10,00,000 per policy year.", "The sum insured is ₹10 lakh per policy year"), ("The sum insured is ₹1.5 crore per policy year.", "The sum insured is Rs 1,50,00,000 per policy year"),
    ("The limit is $5 million for each event.", "The limit is $5,000,000 for each event"), ("The limit is $2,500,000 for each event.", "The limit is $2.5m ... each event")])
def test_the_same_date_or_amount_written_another_way_passes(text, quote): assert check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("The sum insured is Rs. 10,00,000 per policy year.", "The sum insured is ₹1 lakh per policy year"), ("The sum insured is Rs. 10,00,000 per policy year.", "The sum insured is ₹10 crore per policy year"),
    ("The limit is $5 million for each event.", "The limit is $500,000 for each event"), ("Claims must be filed by 31st March 2027.", "Claims must be filed by 21 March 2027"),
    ("The 3rd claim in a year is reviewed.", "The 3 claim in a year is reviewed")])
def test_a_different_date_or_amount_still_fails(text, quote): assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("more", [
    " to the extent permitted by law.", " to the extent that funds are available.", " solely in India.", " exclusively at network hospitals.", " without prior notice.", " in the event of an accident.", " in case of an accident.",
    " on condition that premiums are paid.", " on the condition that premiums are paid.", " insofar as they are reasonable.", " assuming the claim is valid.", " during the policy term.", " at 80% of cost.", " in excess of $500.", " above $500.", " exceeding Rs 500.",
    " at the discretion of the insurer.", " or $500, whichever is lower.", ", whichever is lower.", " capped at $500.", ", limited to $500.", " with the exception of dental bills.", ", barring dental bills.", " net of the deductible.", " in part."])
def test_limits_that_follow_a_quote_are_shown(more):
    c = check("The insurer will pay hospital bills", Source("The insurer will pay hospital bills" + more)); assert c.ok and any("goes on" in d for d in c.differences)


@pytest.mark.parametrize("more", [" in India.", " at network hospitals.", " on time.", " in the member's name.", " over the counter.", " to the hospital.", ". Without a receipt, call us.", "\nDuring your stay\nKeep receipts.", " above all."])
def test_ordinary_endings_are_not_limits(more):
    c = check("The insurer will pay hospital bills", Source("The insurer will pay hospital bills" + more)); assert c.ok and not c.differences


@pytest.mark.parametrize("text, quote", [
    ("We will pay if the member has paid all premiums.", "the member has paid all premiums"), ("We will pay if the member has paid all premiums.", "member has paid all premiums"), 
    ("We will pay provided that the member has paid all premiums.", "the member has paid all premiums"), ("We check whether the member has paid all premiums.", "the member has paid all premiums")])
def test_a_condition_quoted_as_a_fact_is_shown(text, quote):
    c = check(quote, Source(text)); assert c.ok and "just before the quote" in c.differences[0]


@pytest.mark.parametrize("text", ["If in doubt, call us. The member has paid all premiums.", "We asked if anyone knew: the member has paid all premiums.", "The plan provided by us says that the member has paid all premiums."])
def test_a_condition_elsewhere_is_not_shown(text): assert not check("the member has paid all premiums", Source(text)).differences


@pytest.mark.parametrize("text, quote", [
    ("बीमाकर्ता दावा देगा और किराया लेगा।", "बीमाकर्ता दावा दगा और किराया लेगा"), ("பணம் முப்பது நாளில் கொடுக்கப்படும் என்று உள்ளது.", "பணம் முப்பது நாளில் கடககபபடம என்று உள்ளது")])
def test_a_changed_vowel_in_an_indian_language_fails(text, quote):      # only the consonants used to be read
    assert not check(quote, Source(text)).ok and check(text, Source(text)).ok


def test_an_accent_stored_apart_from_its_letter_is_the_same_letter():
    import unicodedata
    text = "The attaché shall file the résumé within ten days."
    assert check(text, Source(unicodedata.normalize("NFD", text))).ok and check(unicodedata.normalize("NFD", text), Source(text)).ok
    assert not check("The attache shall file the resume within ten days", Source(unicodedata.normalize("NFD", text))).ok


@pytest.mark.parametrize("text, quote", [
    ("Members aged 18+ may apply online today.", "Members aged 18 may apply online today"), ("Growth of ~5% is expected this year.", "Growth of 5% is expected this year"),
    ("The cost is about ≈ $500 for each visit.", "The cost is about $500 for each visit"), ("Notice is due within twenty four hours.", "Notice is due within twenty hours")])
def test_a_dropped_plus_or_about_sign_fails(text, quote): assert check(quote, Source(text)).verdict == "changed" and check(text, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("Notice is due within twenty-four (24) hours of admission.", "Notice is due within twenty four hours of admission"), ("Notice is due within twenty four hours of admission.", "Notice is due within 24 hours of admission"),
    ("Claims are paid in 2/3 of cases reviewed.", "Claims are paid in two-thirds of cases reviewed"), ("The member shall pay one-half of the bill.", "The member shall pay ½ of the bill"),
    ("The sum of 18 + 2 members is used.", "The sum of 18 + 2 members is used"), ("Twenty four-wheel vehicles are covered here.", "20 four-wheel vehicles are covered here")])
def test_more_ways_to_write_the_same_number(text, quote): assert check(quote, Source(text)).ok


def test_a_footnote_with_a_limit_is_shown():
    text = "The insurer will pay hospital bills.*\nSend receipts by post.\n* Subject to a 20% co-payment."
    assert "20% co-payment" in check("The insurer will pay hospital bills", Source(text)).differences[0]
    for plain in ("We say *the insurer will pay hospital bills*\n* Send receipts", "**The insurer will pay hospital bills**\n* Send receipts", "The insurer will pay hospital bills*"):
        assert not check("The insurer will pay hospital bills", Source(plain)).differences
    assert check("The insurer will pay hospital bills", Source("The insurer will pay hospital bills in exceptional cases.")).differences


@pytest.mark.parametrize("text, quote, shows", [
    ("At least 20 employees must vote in favour.", "20 employees must vote in favour", "At least"), ("More than 20 employees must vote.", "20 employees must vote", "More than"),
    ("Up to 20 employees may attend.", "20 employees may attend", "Up to"), ("The plan pays approximately $500 per claim filed.", "$500 per claim filed", "approximately"),
    ("The maximum fee is charged at no more than $20 a visit here.", "$20 a visit here", "more than"), ("The fee is a maximum of 5% of the loan.", "5% of the loan", "maximum of"),
    ("Only members over 60 may apply for the discount.", "members over 60 may apply for the discount", "Only"), ("Some members are covered by the plan.", "members are covered by the plan", "Some"),
    ("Few members are covered by the plan.", "members are covered by the plan", "Few")])
def test_a_limit_just_before_the_quote_is_shown(text, quote, shows):
    r = check(quote, Source(text)); assert r.verdict != "changed" and shows in " ".join(r.differences) and not check(text, Source(text)).differences


@pytest.mark.parametrize("text, quote, shows", [
    ("The premium for a member is $50 per month.", "The premium for a member is $50", "per month"), ("The premium for a member is $50/month.", "The premium for a member is $50", "month"),
    ("The premium for a member is $50 a week.", "The premium for a member is $50", "a week"), ("Interest accrues daily at 12% p.a. from the due date.", "Interest accrues daily at 12%", "p.a"),
    ("Interest on late rent is 12% per month.", "Interest on late rent is 12%", "per month"), ("The fee is $20 plus tax.", "The fee is $20", "plus tax"),
    ("The rate for members is 5% above base.", "The rate for members is 5%", "above base"), ("The rate goes up by 50 basis points.", "The rate goes up by 50", "basis"), ("The rate goes up by 50 bps.", "The rate goes up by 50", "bps")])
def test_what_an_amount_is_counted_in_is_shown(text, quote, shows):
    r = check(quote, Source(text)); assert r.ok and shows in " ".join(r.differences) and not check(text, Source(text)).differences


def test_an_amount_in_words_cut_short_fails():
    text = Source("The member shall pay one thousand five hundred rupees.")
    assert check("The member shall pay one thousand", text).verdict == "misleading cut" and check("The member shall pay one thousand five hundred rupees", text).ok


@pytest.mark.parametrize("text, quote", [
    ("The cost was $50. A week later it rose again.", "The cost was $50"), ("There are some. Members are covered by the plan.", "Members are covered by the plan"), ("The loan is $500, plus the member gets a card.", "The loan is $500"),
    ("The price is $20. Plus members get a card.", "The price is $20"), ("The room for members is over. 20 employees may attend.", "20 employees may attend"), ("It has 3 parts. Per the plan, we pay.", "It has 3 parts"),
    ("The fund has one thousand. Five members may draw on it.", "The fund has one thousand")])
def test_the_next_sentence_is_not_part_of_the_amount(text, quote): assert check(quote, Source(text)).ok and not check(quote, Source(text)).differences


def test_a_range_at_the_very_end_of_the_document_is_still_a_range():
    for text in ("The rule applies to sections 3-5.", "The rule applies to sections 3 to 5"):
        assert check("The rule applies to sections 3", Source(text)).verdict == "misleading cut"
    for text in ("The rule applies to sections 3", "The rule applies to sections 3 to"): assert check("The rule applies to sections 3", Source(text)).ok


@pytest.mark.parametrize("text, quote, shows", [
    ("The insurer will pay all claims other than dental claims in full.", "The insurer will pay all claims ... in full", "other than"),
    ("The plan is capped at 5 visits a year.", "The plan is ... 5 visits a year", "capped at"),
    ("The insurer will pay all claims apart from dental claims in full.", "The insurer will pay all claims ... in full", "apart from"),
    ("The insurer may pay the claim in full.", "The insurer ... pay the claim in full", "may"),
    ("The landlord may, in rare cases, enter the flat at night.", "The landlord may ... enter the flat at night", "in rare cases"),
    ("The landlord may with written consent enter the flat at night.", "The landlord may ... enter the flat at night", "with written consent")])
def test_an_exception_or_a_may_hidden_by_dots_is_shown(text, quote, shows):
    r = check(quote, Source(text)); assert r.ok and shows in " ".join(r.differences)


@pytest.mark.parametrize("text, quote, shows", [
    ("Claims must be filed by 3 March 2026.", "Claims must be filed by 3 March", "2026"), ("Claims must be filed by March 3, 2026.", "Claims must be filed by March 3", "2026"),
    ("Claims must be filed by March 2026.", "Claims must be filed by March", "2026"), ("The member must pay the first $100 of each claim.", "The member must pay the first $100", "of each"),
    ("Sales for the year were $5 (in millions).", "Sales for the year were $5", "in millions"), ("Members get free care for 30 days.", "Members get free care", "for 30 days"),
    ("Members get free care for the first year.", "Members get free care", "for the first"), ("The member pays 5% in fees from 2028.", "The member pays 5% in fees", "from 2028")])
def test_the_year_or_the_period_a_quote_stops_before_is_shown(text, quote, shows):
    r = check(quote, Source(text)); assert r.ok and shows in " ".join(r.differences) and not check(text, Source(text)).differences


@pytest.mark.parametrize("text", ["The plaintiff alleges the product caused the harm.", "The plaintiff alleged that the product caused the harm.", "Some critics claim that the product caused the harm."])
def test_an_allegation_quoted_as_a_fact_is_shown(text):
    r = check("the product caused the harm", Source(text)); assert r.ok and "just before the quote" in " ".join(r.differences)


def test_half_a_range_of_percentages_fails():
    text = Source("The rate is between 5% and 9% for members.")
    assert check("The rate is between 5%", text).verdict == "misleading cut" and check("The rate is between 5% and 9%", text).ok


@pytest.mark.parametrize("text, quote", [
    ("The office closes on 3 March. 2026 staff were invited.", "The office closes on 3 March"), ("The insurer shall pay the claim in full.", "The insurer ... pay the claim in full"),
    ("The member files a claim that the form covers.", "The member files a claim"), ("The plan pays for one member of the family.", "The plan pays for one member"),
    ("A claim that is late is paid in part by us.", "is late is paid in part by us"), ("Each claim that the member files is paid.", "the member files is paid")])
def test_ordinary_wording_near_a_quote_shows_no_note(text, quote): assert check(quote, Source(text)).ok and not check(quote, Source(text)).differences


CLAIMS = Source("The insurer shall pay the claim within 30 days.\fThe member must report a loss within 60 days of the event. The \"Insured\" must keep all receipts for two years.")
@pytest.mark.parametrize("answer", [
    '_"{}"_', "__“{}”__", "_'{}'_", "Quote: {}", "**Quote:** {}", "- **Exact quote**: {}", "2. Source text: *{}*", "Supporting excerpt: `{}`", "Quote: {} (page 1)", "**Quote:** {}\n**Page:** 1",
    "| Claim | Quote |\n|---|---|\n| pays | {} |", "| Claim | Exact quote | Page |\n|:--|:--|--:|\n| pays | *{}* | 1 |", "| **Quote** |\n|---|\n| {} |"])
def test_quotes_with_a_label_or_in_a_quote_column_are_checked(answer):
    for text, verdict in (("The insurer shall pay the claim within 90 days", "changed"), ("The insurer shall pay the claim within 30 days", "found")):
        assert [c.verdict for c in check_answer(answer.replace("{}", text), CLAIMS)] == [verdict]


def test_a_wrong_page_beside_a_labelled_quote_is_noticed():
    for answer in ("Quote: {} (page 2)", "**Quote:** {}\n**Page:** 2", "| Quote | Page |\n|---|---|\n| {} | 2 |"):
        assert [c.verdict for c in check_answer(answer.replace("{}", "The insurer shall pay the claim within 30 days"), CLAIMS)] == ["wrong page"], answer


@pytest.mark.parametrize("answer, verdicts", [
    ("Quote: none of the pages cover this", []), ("Quote: No relevant quote was found in the policy", []), ("Quote: not found anywhere in this document", []), ("Quote: N/A", []), ("The price quote: it was sent to the member last week", []), ("| Claim | Quoted price |\n|---|---|\n| the roof | about five hundred dollars |", []),
    ('Quote: section 1 says "The insurer shall pay the claim within 30 days"', ["found"]), ('Quote: "The insurer shall pay the claim within 30 days"', ["found"]), ("Quote:\n> The insurer shall pay the claim within 30 days", ["found"]),
    ('Quote: The "Insured" must keep all receipts for two years', ["found"]), ("| Quote |\n|---|\n| \"The insurer shall pay the claim within 30 days\" |", ["found"]), ("file_name = 'some long text here'", ["not in source"])])
def test_a_label_without_a_quote_is_left_alone(answer, verdicts): assert [c.verdict for c in check_answer(answer, CLAIMS)] == verdicts


@pytest.mark.parametrize("answer", [
    "Quote:\n{}", "**Quote:**\n{}", "Quote 1: {}", "**Quote #2:** {}", "Quote (page 1): {}", "Quote from the policy: {}", "「{}」", "＂{}＂", "<quote>{}</quote>", "| Claim | Quote from policy |\n|---|---|\n| pays | {} |"])
def test_more_ways_to_mark_a_quote_are_checked(answer):
    for text, verdict in (("The insurer shall pay the claim within 90 days", "changed"), ("The insurer shall pay the claim within 30 days", "found")):
        assert [c.verdict for c in check_answer(answer.replace("{}", text), CLAIMS)] == [verdict]


def test_a_label_that_points_elsewhere_has_no_quote():
    for answer in ("Excerpt from the policy: see below for the relevant text", "Quote: see page 4 of the policy document", "Quote:\n\nThe insurer pays late claims on most days"): assert not check_answer(answer, CLAIMS), answer


@pytest.mark.parametrize("answer", ['"{}" — Policy, p. {n}', '"{}" - Policy document (page {n})', '[Page {n}] "{}"', '(page {n}) "{}"', 'Page {n} - "{}"', '### Page {n}\n\n"{}"', '- **Page {n}**\n  "{}"', "Quote (page {n}): {}"])
def test_a_page_in_more_places_is_checked(answer):
    for page, verdict in (("2", "wrong page"), ("1", "found")):
        assert [c.verdict for c in check_answer(answer.replace("{}", "The insurer shall pay the claim within 30 days").replace("{n}", page), CLAIMS)] == [verdict]


def test_a_page_is_not_taken_from_the_quote_before_or_from_a_remark():
    one, two = '"The insurer shall pay the claim"', '"The member must report a loss"'
    source = Source(["The insurer shall pay the claim.", "The member must report a loss."])
    for answer in (f"{one} (page 1) {two}", f"{one} [page 1], {two}", f"Page 1\n{one}\nPage 2\n{two}", f"{one} — Policy, page 1\n{two} — Policy, page 2"): assert [c.verdict for c in check_answer(answer, source)] == ["found"] * 2, answer
    assert [c.verdict for c in check_answer(f"{one} — see also the rule on losses, page 2", source)] == ["found"]


@pytest.mark.parametrize("text, quote, shows", [
    ("The tenant rather than the landlord pays for repairs.", "the landlord pays for repairs", "rather than"), ("The bank stopped offering free accounts to students.", "offering free accounts to students", "stopped"),
    ("It is a myth that the drug cures most cancers.", "the drug cures most cancers", "myth"), ("Doctors disagree that the drug is safe for children.", "the drug is safe for children", "disagree"),
    ("The draft proposed that members pay a fee of $10.", "members pay a fee of $10", "proposed"), ("We would have paid the claim had it been on time.", "We would have paid the claim", "had it been"),
    ("The insurer will pay the claim in the absence of fraud.", "The insurer will pay the claim", "in the absence"), ("The insurer will pay the claim pending an inquiry.", "The insurer will pay the claim", "pending"),
    ("The insurer will pay the claim following a 90 day wait.", "The insurer will pay the claim", "following"), ("The insurer will pay the claim upon receipt of proof.", "The insurer will pay the claim", "upon"),
    ("The insurer will pay the claim in installments over two years.", "The insurer will pay the claim", "installments"), ("Cover is for 30 working days after purchase.", "Cover is for 30", "working"),
    ("The sample must stay at 5 °C in storage.", "The sample must stay at 5", "°C"), ("A rate of 0.5 percentage points applies here.", "A rate of 0.5", "percentage")])
def test_more_limits_and_denials_beside_a_quote_are_shown(text, quote, shows):
    r = check(quote, Source(text)); assert r.ok and shows in " ".join(r.differences)


@pytest.mark.parametrize("text, quote", [("The insurer includes the following items.", "The insurer includes the"), ("The member suggested a new date.", "a new date for the member suggested"), ("The fee falls by half in May.", "The fee falls by half")])
def test_ordinary_wording_near_those_shows_no_note(text, quote): assert not any("note" in d for d in check(quote, Source(text)).differences)


@pytest.mark.parametrize("text, quote", [
    ("The plan covers the first claim of each year.", "The plan covers the 1st claim of each year"), ("The 21st day after signing is the deadline.", "The twenty-first day after signing is the deadline"),
    ("Notice must be given by 5:00 pm on Friday.", "Notice must be given by 5 pm on Friday"), ("The insurer will pay USD 500 to members.", "The insurer will pay $500 to members"),
    ("The insurer will pay 500 dollars to members.", "The insurer will pay $500 to members"), ("The fee is ₹500 for each member.", "The fee is 500 rupees for each member")])
def test_the_same_day_time_or_amount_written_another_way_matches(text, quote): assert check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("The plan covers the second claim of each year.", "The plan covers the 1st claim of each year"), ("Notice must be given by 5:30 pm on Friday.", "Notice must be given by 5 pm on Friday"),
    ("Notice must be given by 5 am on Friday.", "Notice must be given by 5:00 pm on Friday"), ("The insurer will pay $500 to members.", "The insurer will pay USD 500 to members"),
    ("The insurer will pay 500 euros to members.", "The insurer will pay $500 to members"), ("The fee is ₹500 for each member.", "The fee is 5000 rupees for each member")])
def test_a_different_day_time_or_amount_still_fails(text, quote): assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("The fund made a return of -$3.2 million last year", "The fund made a return of $3.2 million last year"),
    ("The fund made a return of −€40 last year", "The fund made a return of €40 last year"),
    ("Net income was $(40) million last year", "Net income was $40 million last year"),
    ("The fee is $12,50 for members each year", "The fee is $1250 for members each year"),      # a decimal comma
])
def test_a_lost_minus_or_decimal_comma_beside_money_fails(text, quote): assert check(quote, Source(text)).verdict == "changed" and check(text, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("The fund made a return of -$40 last year", "The fund made a return of $-40 last year"),
    ("The fee is $5–$10 for members each year", "The fee is $5-$10 for members each year"),
    ("Members must pay 500 EUR for each claim", "Members must pay €500 for each claim"),
    ("Members must pay €500 for each claim", "Members must pay 500 euros for each claim"),
    ("Members must pay £500 for each claim", "Members must pay GBP 500 for each claim"),
    ("The cap is ₹1,50,000 for each member", "The cap is ₹150000 for each member"),
])
def test_more_ways_to_write_an_amount_of_money_match(text, quote): assert check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("The insurer will not pay. Dental care is covered in full by the state.", "the insurer will not pay dental care"),
    ("The tenant may leave. If rent is late the landlord may sue.", "the tenant may leave, if rent is late"),
    ("Cover stops at 65. Years of service count toward it.", "cover stops at 65 years of service"),
])
def test_two_sentences_run_together_fail(text, quote): assert check(quote, Source(text)).verdict == "misleading cut"


@pytest.mark.parametrize("text, quote", [
    ("The tenant may leave. If rent is late the landlord may sue.", "the tenant may leave. if rent is late"),
    ("The tenant may leave. If rent is late the landlord may sue.", "The tenant may leave; if rent is late"),
    ("The tenant may leave. The landlord may sue.", "The tenant may leave The landlord may sue"),      # the capital shows it
    ("Under section 12. Claims must be sent by post.", "under section 12 claims must be sent by post"),
    ("It was sold by Acme Ltd. Customers must pay the fee.", "sold by Acme Ltd. Customers must pay"),
])
def test_two_sentences_quoted_as_two_are_fine(text, quote): assert check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote, shows", [
    ("Patients should avoid taking aspirin before surgery.", "taking aspirin before surgery", "avoid"),
    ("Members must refrain from contacting the other side.", "contacting the other side", "refrain"),
    ("Where the claim is over $500, the insurer may refuse it.", "the insurer may refuse it", "Where the claim"),
    ("When the member is abroad, the insurer pays half the bill.", "the insurer pays half the bill", "When the member"),
    ("In the event of war, the insurer may cancel the policy.", "the insurer may cancel the policy", "In the event"),
    ("Was the insurer required to pay the claim? The court said no.", "the insurer required to pay the claim", "question"),
])
def test_a_condition_first_or_a_question_is_shown(text, quote, shows):
    got = check(quote, Source(text)); assert got.ok and any(shows in d for d in got.differences)


@pytest.mark.parametrize("text, quote", [
    ("The insurer pays hospital bills. Is that enough?", "The insurer pays hospital bills"),
    ("Was the insurer required to pay the claim?", "Was the insurer required to pay the claim?"),
    ("Where to claim is on page 4. The insurer pays hospital bills.", "The insurer pays hospital bills"),
])
def test_a_question_or_a_where_elsewhere_shows_no_note(text, quote): assert check(quote, Source(text)).ok and not check(quote, Source(text)).differences


def test_a_line_that_looks_like_a_page_header_can_still_be_quoted():
    fees = Source([f"Policy schedule for every member\nThe fee for year {i} is ${463 + i * 37} a member.\nRoom rent is capped.\nPage {i}" for i in (1, 2, 3, 4)])
    assert check("The fee for year 2 is $537 a member", fees, 2).ok
    assert check("The fee for year 2 is $537 a member", fees, 3).verdict == "wrong page"
    assert not check("The fee for year 2 is $574 a member", fees).ok
    assert check("Policy schedule for every member", fees).ok


TWO_PAGES = Source(["The insurer shall pay hospital bills in full.", "Members may appeal to the board within 30 days."])


@pytest.mark.parametrize("answer", ['"{}" at page 1', '"{}" appears on page 1', '"{}" is found on page 1', '"{}", found on page 1', '"{}" {{page 1}}', '"{}"\n\n(page 1)', '"{}"\n— page 1',
                                    '> {}\n>\n> — page 1', '> {}\n>\n> — Policy, page 1', '> {}\n\n— Policy, page 1', '> {}\n(page 1)', 'Page 1 says that "{}"', 'On page 1, the policy clearly says that "{}"', '"{}" | page 1'])
def test_a_page_given_in_these_places_is_checked(answer):
    assert [c.verdict for c in check_answer(answer.format("Members may appeal to the board within 30 days"), TWO_PAGES)] == ["wrong page"]
    assert [c.verdict for c in check_answer(answer.replace("1", "2").format("Members may appeal to the board within 30 days"), TWO_PAGES)] == ["found"]


def test_heavy_quote_marks_are_checked(): assert check_answer("❝Members may appeal to the board within 90 days❞", TWO_PAGES)[0].verdict == "changed"


def test_a_page_line_for_the_next_quote_is_not_taken():
    answer = '"The insurer shall pay hospital bills in full"\n\nPage 2:\n"Members may appeal to the board within 30 days"'
    assert all(c.ok for c in check_answer(answer, TWO_PAGES))
    answer = '> The insurer shall pay hospital bills in full\n\n(page 2) "Members may appeal to the board within 30 days"'
    assert all(c.ok for c in check_answer(answer, TWO_PAGES))


def test_keep_says_so_when_it_cannot_write_the_claims(tmp_path, capsys):
    (tmp_path / "s.txt").write_text("Claims must be made within 30 days."); (tmp_path / "a.txt").write_text('"Claims must be made within 30 days"'); (tmp_path / "a.json").write_text('[{"quote": "Claims must be made within 30 days"}]')
    source, kept = ["--source", str(tmp_path / "s.txt"), "--keep"], tmp_path / "kept.json"
    assert main([str(tmp_path / "a.txt"), *source, str(kept)]) == 2 and ".json" in capsys.readouterr().err and not kept.exists()
    assert main([str(tmp_path / "a.json"), *source, str(tmp_path / "missing" / "kept.json")]) == 2 and "can't write" in capsys.readouterr().err


def test_a_page_under_quote_marks_inside_a_block_quote_is_checked():
    answer = '> "Members may appeal to the board within 30 days"\n> — Policy, page {}'
    assert [check_answer(answer.format(n), TWO_PAGES)[0].verdict for n in (1, 2)] == ["wrong page", "found"]


@pytest.mark.parametrize("text, quote, shows", [
    ("No claim, however small, will be paid without a receipt.", "will be paid without a receipt", "No claim"),
    ("The policy covers fire. Not covered: loss from flood and storm.", "loss from flood and storm", "Not covered"),
    ("What we exclude:\nDamage by pests\nLoss from flood and storm", "Loss from flood and storm", "What we exclude"),      # a PDF often loses the bullets
    ("Cover includes everything but loss from flood and storm.", "loss from flood and storm", "everything but"),
    ("There is little evidence that the product cures the disease.", "the product cures the disease", "little evidence that"),
    ("Critics say the company hid its losses from investors.", "the company hid its losses from investors", "Critics say"),
    ("The jury was told that the company hid its losses.", "the company hid its losses", "told that"),
    ("The insurer may pay the claim in full.", "pay the claim in full", "may"),
    ("The insurer could have paid the claim in full.", "paid the claim in full", "could have"),
    ("The company plans to cut 500 jobs in Europe.", "cut 500 jobs in Europe", "plans to"),
    ("The company is expected to pay a dividend of $5.", "pay a dividend of $5", "expected to"),
    ("Net income was (1,234) for the year.", "Net income was 1,234 for the year", "(1,234)"),                               # how accounts write a loss
    ("The result was (5.2) million for the year.", "The result was 5.2 million for the year", "(5.2)"),
])
def test_a_denial_a_plan_or_a_loss_beside_a_quote_is_shown(text, quote, shows):
    c = check(quote, Source(text))
    assert c.ok and any(shows in d for d in c.differences)


@pytest.mark.parametrize("text, quote", [
    ("The office opens at 10:30 on most working days.", "on most working days"),
    ("The policy has two parts: the insurer pays the claim.", "the insurer pays the claim"),
    ("From May pay rises by 5% each year.", "pay rises by 5% each year"),
    ("The member has to pay the first part.", "pay the first part"),
    ("Net income was (1,234) for the year.", "Net income was (1,234) for the year"),
    ("The rule (2.1) applies to every member.", "The rule (2.1) applies to every member"),
    ("There is good evidence that the product cures the disease.", "the product cures the disease"),
])
def test_ordinary_wording_near_a_denial_or_plan_shows_no_note(text, quote): assert check(quote, Source(text)).ok and not check(quote, Source(text)).differences


@pytest.mark.parametrize("text, quote", [
    ("The insurer shall pay the claim.[12] It shall also notify the member.", "The insurer shall pay the claim. It shall also notify the member"),
    ("The drug reduced deaths[3, 4] in older patients.", "The drug reduced deaths in older patients"),
    ("The drug reduced deaths. [5–7] It had few side effects.", "The drug reduced deaths. It had few side effects"),
    ("The rate is 7.50% a year on deposits.", "The rate is 7.5% a year on deposits"),
    ("The plant costs $5.0 million to build.", "The plant costs $5 million to build"),
])
def test_citation_marks_and_trailing_zeros_do_not_fail_an_honest_quote(text, quote): assert check(quote, Source(text)).ok and check(text, Source(text)).ok


@pytest.mark.parametrize("text, quote", [
    ("Pay the rent within [30] days of the notice.", "Pay the rent within days of the notice"),      # a number in a template, not a citation
    ("It applies to version 2.10 of the software.", "It applies to version 2.1 of the software"),
    ("The rate is 7.05% a year on deposits.", "The rate is 7.5% a year on deposits"),
    ("The insurer shall not[12] pay the claim in full.", "The insurer shall pay the claim in full"),
])
def test_numbers_that_matter_still_fail(text, quote): assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("answer", ['"{}" (p 1)', '"{}" (Page one)', '"{}". (Page 1)', '"{}"; page 1', 'Page 1, paragraph 2: "{}"', 'As page 1 puts it, "{}"'])
def test_a_page_in_still_more_places_is_checked(answer):
    quote = "Members may appeal to the board within 30 days"
    assert [c.verdict for c in check_answer(answer.format(quote), TWO_PAGES)] == ["wrong page"]
    assert [c.verdict for c in check_answer(answer.replace("age 1", "age 2").replace("p 1", "p 2").replace("one", "two").format(quote), TWO_PAGES)] == ["found"]


@pytest.mark.parametrize("between", [". (page 2) ", "; page 2 says "])
def test_a_page_before_the_next_quote_stays_with_it(between):
    assert all(c.ok for c in check_answer(f'"The insurer shall pay hospital bills in full"{between}"Members may appeal to the board within 30 days"', TWO_PAGES))


@pytest.mark.parametrize("answer", ["Supporting text: {}", "Relevant passage: {}", "### Quote\n\n{}", "**Quote**\n{}", "| Claim | Supporting text |\n|---|---|\n| Appeals | {} |"])
def test_more_labels_for_a_quote_are_read(answer):
    assert [c.verdict for c in check_answer(answer.format("Members may appeal to the board within 90 days"), TWO_PAGES)] == ["changed"]


@pytest.mark.parametrize("wrap", ["{}", "```json\n{}\n```", "Here you go:\n\n```json\n{}\n```\n"])
def test_json_saved_as_text_is_read_as_claims(wrap):
    claims = [{"claim": "You have a month to appeal to the board", "quote": "Members may appeal to the board within 30 days", "page": n} for n in (1, 2)]
    assert [c.verdict for c in check_answer(wrap.format(json.dumps(claims, indent=1)), TWO_PAGES)] == ["wrong page", "found"]      # the claim isn't a quote


@pytest.mark.parametrize("more", ["whenever premiums are paid", "till age 60", "resulting from an accident", "caused by an accident", "arising out of an accident", "with prior approval", "with our written consent",
                                  "from the second year", "under 60 years of age", "aged 18 to 60", "that is medically necessary", "which are pre-approved", "; provided that notice is given", "; subject to clause 9"])
def test_still_more_limits_after_a_quote_are_shown(more):
    c = check("The insurer will pay for surgery", Source(f"The insurer will pay for surgery{'' if more[0] == ';' else ' '}{more}."))
    assert c.ok and any(more.strip("; ").split()[0] in d for d in c.differences)


@pytest.mark.parametrize("before", ["Previously, ", "Formerly, ", "Until 2020, ", "Under the old rules, "])
def test_an_old_rule_quoted_as_the_rule_is_shown(before):
    c = check("members paid nothing for care at home", Source(f"{before}members paid nothing for care at home."))
    assert c.ok and any(before.split()[0].strip(",") in d for d in c.differences)


@pytest.mark.parametrize("more", ["with a doctor of your choice", "that the member asks for", "from the hospital directly", ". Provided forms are in the annex", "; the forms are in the annex", "under the plan", "with care"])
def test_ordinary_endings_like_those_show_no_note(more):
    c = check("The insurer will pay for surgery", Source(f"The insurer will pay for surgery{'' if more[0] in '.;' else ' '}{more}."))
    assert c.ok and not c.differences


@pytest.mark.parametrize("text, quote, shows", [
    ("The rate rose from 5% to 7% in April.", "The rate rose from 5%", "to 7%"),
    ("The fee fell from $50 to $40 in April.", "The fee fell from $50", "to $40"),
    ("The insurer must pay within 30 days (60 days for theft).", "The insurer must pay within 30 days", "60 days"),
    ("The member pays a fee of $50 ($80 for families).", "The member pays a fee of $50", "$80"),
    ("Example: the member shall pay a fee of $50 each year.", "the member shall pay a fee of $50 each year", "Example:"),
    ("Draft wording: the member shall pay a fee of $50.", "the member shall pay a fee of $50", "Draft wording:"),
    ("This section is repealed. The member shall pay a fee of $50.", "The member shall pay a fee of $50", "This section is repealed"),
])
def test_a_second_amount_an_example_or_a_repeal_is_shown(text, quote, shows):
    c = check(quote, Source(text))
    assert any(shows in d for d in c.differences)


@pytest.mark.parametrize("text, quote", [
    ("The insurer must pay within 30 days (see section 5).", "The insurer must pay within 30 days"),
    ("Interest is paid at 5% to members in India.", "Interest is paid at 5%"),
    ("Notice period: the member shall give 30 days.", "the member shall give 30 days"),
    ("The old law was repealed in 2010 and replaced. Later on, much changed. The member shall pay a fee of $50.", "The member shall pay a fee of $50"),
])
def test_ordinary_wording_near_an_amount_shows_no_note(text, quote): assert check(quote, Source(text)).ok and not check(quote, Source(text)).differences


@pytest.mark.parametrize("said, written", [("£5 000", "£5,000"), ("£5,000", "£5 000"), ("1 250 000 members", "1,250,000 members"), ("1,250,000 members", "1 250 000 members")])
def test_big_numbers_written_with_spaces_or_commas_match(said, written): assert check(f"The plan covers {written} in all", Source(f"The plan covers {said} in all.")).ok


@pytest.mark.parametrize("said, written", [("£5 000", "£5"), ("£5 000", "£50,000"), ("£5,000", "£5 001")])
def test_part_of_a_number_written_with_spaces_still_fails(said, written): assert not check(f"The plan covers {written} in all", Source(f"The plan covers {said} in all.")).ok


@pytest.mark.parametrize("text, quote, shows", [
    ("It is unlawful to record a call without consent.", "to record a call without consent", "unlawful"),
    ("It is illegal to sell alcohol to minors in this state.", "to sell alcohol to minors in this state", "illegal"),
    ("The insurer has yet to pay the claim in full.", "pay the claim in full", "yet to"),
    ("The insurer has yet to pay the claim in full.", "to pay the claim in full", "yet"),
    ("The seller forgot to disclose the defect in writing.", "disclose the defect in writing", "forgot to"),
    ("The seller is said to have disclosed the defect in writing.", "have disclosed the defect in writing", "said to"),
    ("The plaintiff contends that the brakes had failed before the crash.", "the brakes had failed before the crash", "contends that"),
    ("The seller falsely stated that the roof was new in 2020.", "the roof was new in 2020", "falsely stated that"),
    ("According to the plaintiff, the brakes had failed before the crash.", "the brakes had failed before the crash", "According to the plaintiff"),
    ("Tenants can keep pets with the landlord's written consent.", "Tenants can keep pets", "with the landlord's"),
    ("Nearly half of patients recovered fully.", "half of patients recovered fully", "Nearly"),
])
def test_unlawful_not_done_yet_and_one_sides_story_are_shown(text, quote, shows):
    c = check(quote, Source(text))
    assert any(shows in d for d in c.differences)


@pytest.mark.parametrize("text, quote", [
    ("It is lawful to record a call with one party present.", "to record a call with one party present"),
    ("According to section 5, the member shall pay a fee of $50.", "the member shall pay a fee of $50"),
    ("The report stated that the roof was new in 2020.", "the roof was new in 2020"),
    ("The rules are clear, yet the member shall pay a fee of $50.", "the member shall pay a fee of $50"),
])
def test_ordinary_lead_ins_show_no_note(text, quote): assert check(quote, Source(text)).ok and not check(quote, Source(text)).differences


@pytest.mark.parametrize("text, quote", [
    ("He earned £30k–£40k a year.", "He earned £30k"),
    ("The fund raised $5m-$10m in May.", "The fund raised $5m"),
    ("The fund raised $5 million - $10 million in May.", "The fund raised $5 million"),
    ("The share of staff who left was 30%–40% in May.", "The share of staff who left was 30%"),
])
def test_half_of_a_range_with_a_unit_on_both_sides_fails(text, quote): assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("text, quote, notes", [
    ("The fund grew from $5 million to $10 million in May.", "The fund grew from $5 million", 1),
    ("He earned £30k—more than most.", "He earned £30k", 0),
    ("The fund raised $5 million - 20 backers joined.", "The fund raised $5 million", 0),
    ("He earned £30k–£40k a year.", "He earned £30k–£40k a year", 0),
])
def test_other_text_after_a_big_amount_passes(text, quote, notes): assert check(quote, Source(text)).ok and len(check(quote, Source(text)).differences) == notes


CLAIM_THEN_DENTAL = Source(["A member must report a claim within 30 days of returning home.", "Dental care is covered up to $500 in an emergency."])


@pytest.mark.parametrize("answer", [
    '<quote page="2">A member must report a claim within 30 days of returning home</quote>',
    '<quote source="policy.pdf" page=2>A member must report a claim within 30 days of returning home</quote>',
    '"A member must report a claim within 30 days of returning home"\nSource: page 2',
    '"A member must report a claim within 30 days of returning home."\n- **Source:** Policy.pdf, p. 2',
])
def test_a_wrong_page_in_a_tag_or_a_source_line_is_caught(answer): assert [c.verdict for c in check_answer(answer, CLAIM_THEN_DENTAL)] == ["wrong page"]


def test_each_tag_keeps_its_own_page():
    answer = '<quote>Dental care is covered up to $500</quote>\n<quote page="1">A member must report a claim within 30 days</quote>\n<quote page="1">Dental care is covered up to $500</quote>'
    assert [c.verdict for c in check_answer(answer, CLAIM_THEN_DENTAL)] == ["found", "found", "wrong page"]


@pytest.mark.parametrize("answer", [
    '"A member must report a claim within 30 days of returning home"\nSource: page 1', '<quote page="1">A member must report a claim within 30 days of returning home</quote>',
    '"A member must report a claim within 30 days of returning home"\nSource: the policy. Dental care is on page 2.',
])
def test_a_right_page_in_a_tag_or_a_source_line_passes(answer): assert [c.verdict for c in check_answer(answer, CLAIM_THEN_DENTAL)] == ["found"]


def test_text_after_verbatim_is_checked(): assert [c.verdict for c in check_answer("Verbatim: A member must report a claim within 60 days of returning home.", CLAIM_THEN_DENTAL)] == ["changed"]


@pytest.mark.parametrize("answer", [
    'The policy says "The insurer shall pay the claim within 60 days of the report.',
    "The policy says “The insurer shall pay the claim within 60 days of the report.\n\nThat is all.",
    "“The insurer shall pay the claim within 60 days of the report.\n\n“Dental care is not covered by this policy at all.”",      # books open each paragraph and close only the last
    'It covers "theft". It also says "The insurer shall pay the claim within 60 days of the report.',
])
def test_a_quote_with_no_closing_mark_is_still_checked(answer):
    found = check_answer(answer, Source("The insurer shall pay the claim within 30 days of the report. Dental care is not covered by this policy at all."))
    assert found[0].verdict == "changed" and "no closing quote mark" in found[0].differences[-1]


@pytest.mark.parametrize("answer", ['A 5" pipe is covered by this policy for theft.', 'A pipe of 5 " across is covered by this policy.', 'The word "theft" is covered by this policy for a year.',
                                    'It says "theft" and "fire" are covered by this policy.', 'The policy covers pipes of 5", 6" and 7" for theft.', 'She asked "why?" and left the office without a word.'])
def test_inch_marks_and_short_quotes_are_not_an_open_quote(answer): assert check_answer(answer, Source("Theft is covered.")) == []


def test_an_honest_quote_with_no_closing_mark_passes():
    found = check_answer('It says "The insurer shall pay the claim. (page 1)', Source("The insurer shall pay the claim. Dental care is out."))
    assert [c.verdict for c in found] == ["found"]
    found = check_answer('It says "The insurer shall pay the claim. (page 2)', Source(["The insurer shall pay the claim.", "Dental care is out."]))
    assert [c.verdict for c in found] == ["wrong page"]


@pytest.mark.parametrize("source,quote", [
    ("It is a common misconception that the insurer will pay for dental care.", "the insurer will pay for dental care"),
    ("The insurer used to pay for dental care in full.", "pay for dental care in full"),
    ("The dose is 5 mg per kg of body weight.", "The dose is 5 mg"),
    ("The dose is 5 mg/kg of body weight.", "The dose is 5 mg"),
    ("The dose is 5 mg twice a day.", "The dose is 5 mg"),
    ("You are covered for theft so far as the law allows.", "You are covered for theft"),
    ("He was acquitted of stealing money from the bank.", "stealing money from the bank"),
    ("The insurer may at its discretion pay the whole claim.", "pay the whole claim"),
    ("The insurer lacks the power to pay the whole claim.", "to pay the whole claim"),
])
def test_old_habits_rates_and_missing_powers_show_a_note(source, quote):
    found = check(quote, Source(source)); assert found.ok and found.differences


@pytest.mark.parametrize("source,quote", [
    ("The tool is used to pay for dental care in full.", "pay for dental care in full"),
    ("The dose is 5 mg. Per our policy, it is free.", "The dose is 5 mg"),
    ("The black car belongs to the insured member.", "car belongs to the insured member"),
])
def test_similar_words_show_no_note(source, quote): assert check(quote, Source(source)).differences == []


def test_a_raised_footnote_number_can_be_left_out():
    assert check("Payment is due within 30 days. Then it is late", Source("Payment is due within 30 days.¹ Then it is late.")).verdict == "found"
    assert not check("The room is 30 m wide and is insured", Source("The room is 30 m² wide and is insured.")).ok


BROKEN = "A CSP may bind an AAL1 au-\nthenticator to an account. The writ-\nten no-\ntice is sent by the sys‐\ntem within 30 days. First- and second-year members do not pay."


@pytest.mark.parametrize("quote", ["CSP may bind an AAL1 au- thenticator", "writ- ten no- tice is sent", "The writ- ten no- tice is sent by the sys‐ tem",
                                   "sent by the sys‐ tem within 30 days", "First- and second-year members do not pay", "no- tice is sent"])
def test_a_word_split_by_a_pdf_line_matches_wherever_it_is_in_the_quote(quote): assert check(quote, Source(BROKEN)).verdict == "found"


def test_a_split_word_hides_nothing():
    assert check("is sent by the sys- tem within 60 days", Source(BROKEN)).verdict == "changed"
    assert check("The writ- ten no- tice is sent", Source(["Cover page.", BROKEN]), page=1).verdict == "wrong page"
    assert check("First- and second-year members do", Source(BROKEN)).verdict == "misleading cut"
    assert [c.verdict for c in check_answer('It says "bind an AAL2 au- thenticator".', Source(BROKEN))] == ["changed"]


@pytest.mark.parametrize("source,quote", [
    ("The applicant's ownership of the machine-readable card is confirmed.", "The **applicant**'s ownership of the `machine`-readable card"),
    ("The applicant's ownership of the machine-readable card is confirmed.", "ownership of the machine-**readable** card is confirmed"),
    ("The **applicant**'s ownership of the `machine`-readable card is confirmed.", "The applicant's ownership of the machine-readable card"),
    ("The user's card & licence are checked.", "The user&#39;s card &amp; licence are checked"),
])
def test_bold_code_and_html_marks_inside_a_word_change_nothing(source, quote): assert check(quote, Source(source)).verdict == "found"


def test_marks_do_not_hide_a_change():
    assert check("The fee is 5**3 pounds", Source("The fee is 53 pounds.")).verdict == "changed"
    assert check("The user&#39;s card is not checked", Source("The user's card is checked.")).verdict == "changed"
    assert check("The table says A&amp;B are paid", Source("The table says A&amp;B are paid.")).verdict == "found"
    assert [c.verdict for c in check_answer('[{"quote": "The user&#39;s card is checked"}]', Source("The user's card is checked."))] == ["found"]


@pytest.mark.parametrize("text, quote, note", [
    ("The plan covers glasses. This does not apply to adults.", "The plan covers glasses.", "This does not apply"),
    ("The plan covers new glasses. This benefit doesn't apply to adults.", "The plan covers new glasses", "This benefit doesn't apply"),
    ("The tenant must pay all repairs. This clause was repealed in 2020.", "The tenant must pay all repairs", "This clause was repealed"),
    ("The tenant must pay all repairs. This applies only to shops.", "The tenant must pay all repairs", "This applies only to shops"),
    ("It would be wrong to say the tenant must pay all repairs.", "the tenant must pay all repairs", "wrong to say"),
    ("It is misleading to claim that the tenant must pay all repairs.", "tenant must pay all repairs", "misleading to claim that the"),
    ("Under the repealed Act, the tenant must pay all repairs.", "the tenant must pay all repairs", "Under the repealed Act"),
    ("From 2030, members will pay no fee for scans.", "members will pay no fee for scans", "From 2030"),
    ("With effect from 1 January 2030, members will pay no fee for scans.", "members will pay no fee for scans", "With effect from 1 January 2030"),
])
def test_a_later_start_or_a_sentence_that_takes_it_back_is_shown(text, quote, note):
    c = check(quote, Source(text))
    assert c.ok and any(note in d for d in c.differences), c


@pytest.mark.parametrize("text, quote", [
    ("The plan covers glasses. This applies to adults and children.", "The plan covers glasses."), ("The plan covers glasses. This is a popular benefit.", "The plan covers glasses."),
    ("The plan covers glasses.\n\nDental care\nThis does not apply to adults.", "The plan covers glasses."), ("The tenant must pay all repairs. The lift was replaced in 2020.", "The tenant must pay all repairs"),
    ("It is right to say the tenant must pay all repairs.", "the tenant must pay all repairs"), ("From London, members will pay no fee for scans.", "members will pay no fee for scans"),
])
def test_ordinary_sentences_around_a_quote_add_no_note(text, quote):
    c = check(quote, Source(text))
    assert c.ok and not c.differences, c


@pytest.mark.parametrize("text, quote, ok", [
    ("Interest is 1½% per month on late bills.", "Interest is 1.5% per month on late bills", True), ("Interest is 1½% per month on late bills.", "Interest is 1 1/2% per month on late bills", True),
    ("Take 2 3/4 tablets every day with food.", "Take 2.75 tablets every day with food", True), ("Interest is 1.5% per month on late bills.", "Interest is 1½% per month on late bills", True),
    ("Interest is 1½% per month on late bills.", "Interest is 1% per month on late bills", False), ("Interest is 1½% per month on late bills.", "Interest is 11/2% per month on late bills", False),
    ("Interest is 1½% per month on late bills.", "Interest is 1.25% per month on late bills", False), ("Interest is 1½% per month on late bills.", "½% per month on late bills", False),
    ("Take ½ tablet every day with food.", "Take 1½ tablet every day with food", False),
])
def test_a_half_written_as_a_fraction_or_a_decimal(text, quote, ok): assert check(quote, Source(text)).ok is ok


def test_double_corner_quote_marks_are_read():
    source = Source("Members must report a claim within 30 days of returning home.")
    assert [c.ok for c in check_answer("『Members must report a claim within 60 days of returning home』 and 『report a claim within 30 days』", source)] == [False, True]


@pytest.mark.parametrize("text,quote", [
    ("Profit doubled in phase 2. The drug harmed patients in phase 3.", "Profit doubled in phase 2 ... patients in phase 3"),
    ("The fine is Rs 5. The bribe was paid by the owner.", "The fine is ... paid by the owner"),
    ("The fees are listed in Schedule 4. Members over 60 pay nothing.", "listed in Schedule 4 members over 60 pay nothing"),
    ("The fees are listed in Schedule 14. Members over 60 pay nothing.", "listed in Schedule 14 members over 60 pay nothing"),
])
def test_a_sentence_can_end_in_a_number(text, quote):
    assert not check(quote, Source(text)).ok


@pytest.mark.parametrize("text,quote", [
    ("Profit doubled in phase 2. The drug harmed patients in phase 3.", "Profit doubled in phase 2. The drug harmed patients in phase 3"),
    ("Section 12. The insurer will pay hospital bills.", "Section 12 the insurer will pay hospital bills"),
    ("Section 4. The insurer will pay hospital bills.", "Section 4 the insurer will pay hospital bills"),
    ("The insurer will pay:\n1. Hospital bills for the member\n2. Dental bills for the member", "The insurer will pay ... Dental bills for the member"),
    ("The rate is 4. 5 is the most we charge anyone.", "The rate is 4. 5 is the most we charge anyone"),
])
def test_numbers_that_do_not_hide_a_break(text, quote):
    assert check(quote, Source(text)).ok


@pytest.mark.parametrize("text,quote,said", [
    ("He served as vice president of the company for six years.", "president of the company for six years", "vice"),
    ("She is the former chief executive of the bank in London.", "chief executive of the bank in London", "former"),
    ("The acting director of the agency resigned on Monday.", "director of the agency resigned on Monday", "acting"),
    ("The proposed merger of the two banks was announced in May.", "merger of the two banks was announced in May", "proposed"),
    ("The so-called cure for the disease was sold online.", "cure for the disease was sold online", "called"),
    ("The insurer will provide temporary cover for the building.", "The insurer will provide ... cover for the building", "temporary"),
    ("The vendor will provide limited support on weekends and holidays.", "The vendor will provide ... support on weekends and holidays", "limited"),
    ("Pay the fee by Friday or else the order is cancelled.", "Pay the fee by Friday", "or else"),
    ("You can cancel within 14 days, otherwise a fee applies to the order.", "You can cancel within 14 days", "otherwise"),
    ("Before 2020, members could claim the full cost of glasses.", "members could claim the full cost of glasses", "Before 2020"),
    ("In theory, the plan pays for all treatment abroad.", "the plan pays for all treatment abroad", "In theory"),
    ("It remains to be proven that the drug cures migraine in adults.", "the drug cures migraine in adults", "remains to be proven"),
    ("The judge dismissed the claim that Acme stole the design.", "Acme stole the design", "dismissed"),
    ("She was cleared of fraud and theft in June 2021.", "fraud and theft in June 2021", "cleared of"),
    ("The price starts at £40 for each adult guest.", "£40 for each adult guest", "starts at"),
    ("Prices from £40 for each adult guest per night.", "£40 for each adult guest per night", "from"),
])
def test_more_words_that_change_what_a_quote_means(text, quote, said):
    r = check(quote, Source(text))
    assert r.ok and said in " ".join(r.differences), r


@pytest.mark.parametrize("text,quote", [
    ("A trustee acting in good faith is protected from any claim.", "in good faith is protected from any claim"),
    ("The board proposed the merger of the two banks in May.", "the merger of the two banks in May"),
    ("The price rose from £40 in May for each adult guest.", "£40 in May for each adult guest"),
    ("In 2015, members could claim the full cost of glasses.", "members could claim the full cost of glasses"),
    ("The smoke cleared of its own accord in the morning.", "its own accord in the morning"),
])
def test_ordinary_uses_of_those_words_add_no_note(text, quote):
    r = check(quote, Source(text))
    assert r.ok and not r.differences, r
