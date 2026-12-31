from info_pipeline.cli import exit_code
from info_pipeline.runner import RunSummary


def summary(**counts: int) -> RunSummary:
    return RunSummary(source="kawasaki-events", **counts)


def test_stops_with_an_error_when_nothing_could_be_fetched_so_github_mails_the_owner():
    assert exit_code([summary(errors=1)]) == 1


def test_stops_with_an_error_when_the_only_file_of_a_source_was_fetched_but_could_not_be_read():
    assert summary(fetched=1, changed=1, errors=1).status == "partial"
    assert exit_code([summary(fetched=1, changed=1, errors=1)]) == 1


def test_stops_with_an_error_when_more_than_a_tenth_went_wrong_since_a_changed_layout_fails_page_by_page():
    assert exit_code([summary(fetched=300, changed=300, records=260, errors=40)]) == 1


def test_stops_with_an_error_when_a_source_gave_no_page_at_all_even_if_nothing_went_wrong_on_the_way():
    assert exit_code([summary()]) == 1


def test_does_not_call_the_owner_for_a_few_pages_or_rows_that_failed_since_those_are_kept_and_read_again():
    assert exit_code([summary(fetched=300, errors=1)]) == 0
    assert exit_code([summary(fetched=1, changed=1, records=3986, errors=3)]) == 0


def test_does_not_call_the_owner_for_a_day_on_which_nothing_changed_or_a_source_switched_off_on_purpose():
    assert exit_code([summary(fetched=300)]) == 0
    assert exit_code([RunSummary(source="kawasaki-events", skipped=True)]) == 0


def test_one_broken_source_is_enough_and_the_others_are_not_blamed(capsys):
    broken = RunSummary(source="yokohama-events", fetched=1, changed=1, errors=1)
    assert exit_code([summary(fetched=300), broken]) == 1
    out = capsys.readouterr().out
    assert out == "::error::yokohama-events: うまく読めていない（取得1件、記録0件、失敗1件）\n"
