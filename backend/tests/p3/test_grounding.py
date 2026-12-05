from app.agent.grounding import check, extract_numbers

TOOL_OUT = [
    {"data": [{"id": "ev-bps-124-boiler-heating-plant-system-table", "value": "2",
               "excerpt": "Rated 2 (Good); installed 2011; repair $205,000; replacement $4,109,000"},
              {"id": "ev-bps-124-boiler-heating-plant-work-orders", "value": "171",
               "observed_date": "2022-03-03 to 2026-11-26"}]},
    {"delta_line_usd": 3904000.0, "utilization": 1.311},
]
IDS = ["ev-bps-124-boiler-heating-plant-system-table", "ev-bps-124-boiler-heating-plant-work-orders"]


def test_extracts_money_scales_and_skips_ids():
    ms = extract_numbers("BPS-124 had 171 tickets; +$3.90M line; $205,000 repair; WO-S-016731; 2026-11-26")
    assert [(m.text, m.value, m.scale) for m in ms] == [
        ("171", 171.0, 1.0), ("$3.90M", 3.9, 1e6), ("$205,000", 205000.0, 1.0)]


def test_grounded_answer_passes():
    text = ("The boiler is rated 2, installed 2011, yet 171 failure tickets were logged "
            "[ev-bps-124-boiler-heating-plant-work-orders]. Replacing it adds $3.90M (line item); "
            "replacement is $4,109,000. Utilization is 131%. Last ticket 2026-11-26.")
    r = check(text, TOOL_OUT, known_ids=IDS)
    assert r.grounded, r
    assert r.numbers_checked >= 6


def test_invented_number_flagged():
    r = check("About 200 tickets and a $5M fix.", TOOL_OUT, known_ids=IDS)
    assert not r.grounded
    assert set(r.ungrounded_numbers) == {"200", "$5M"} or "200" in r.ungrounded_numbers


def test_rounding_must_match_written_precision():
    assert check("$3.9M", TOOL_OUT).grounded
    assert not check("$3.8M", TOOL_OUT).grounded
    assert not check("$4.0M", TOOL_OUT).grounded  # 3.904 rounds to 3.9, not 4.0


def test_unknown_citation_and_date_flagged():
    r = check("Rated 2 [ev-made-up-id] on 2020-01-01.", TOOL_OUT, known_ids=IDS)
    assert r.unknown_citations == ["ev-made-up-id"] and r.ungrounded_dates == ["2020-01-01"]
    assert not r.grounded


def test_allowed_numbers_from_question():
    assert check("You asked about 5 meetings.", TOOL_OUT, allowed_numbers=[5]).grounded
