import pytest

from info_pipeline.cli import select_adapters

ADAPTERS = {"yokohama-parks": "P", "kawasaki-events": "E", "yokohama-libraries": "L"}


def test_runs_every_source_with_all():
    assert select_adapters(ADAPTERS, run_all=True, source=None, exclude=[]) == ["P", "E", "L"]


def test_skips_excluded_sources_with_all_so_one_that_is_down_can_be_left_out():
    assert select_adapters(ADAPTERS, run_all=True, source=None, exclude=["yokohama-parks", "yokohama-libraries"]) == [
        "E"
    ]


def test_runs_one_named_source_even_when_it_is_excluded_since_naming_it_is_deliberate():
    assert select_adapters(ADAPTERS, run_all=False, source="yokohama-parks", exclude=["yokohama-parks"]) == ["P"]


def test_rejects_an_unknown_source_to_exclude_so_a_typo_does_not_silently_run_it():
    with pytest.raises(SystemExit, match="unknown-source"):
        select_adapters(ADAPTERS, run_all=True, source=None, exclude=["unknown-source"])


def test_offers_a_dedupe_command_that_rescans_saved_data(capsys):
    from info_pipeline.cli import main

    with pytest.raises(SystemExit) as exit_info:
        main(["dedupe", "--help"])
    assert exit_info.value.code == 0
    assert "重複" in capsys.readouterr().out


def test_offers_a_command_that_takes_ended_events_off_the_site(capsys):
    from info_pipeline.cli import main

    with pytest.raises(SystemExit) as excinfo:
        main(["expire-events", "--help"])
    assert excinfo.value.code == 0
    assert "終了したイベント" in capsys.readouterr().out


def test_the_day_that_decides_whether_an_event_has_ended_is_the_date_in_japan_not_on_the_machine():
    from datetime import UTC, date, datetime

    from info_pipeline.clock import japan_today

    assert japan_today(datetime(2026, 12, 20, 15, 0, tzinfo=UTC)) == date(2026, 12, 21)
    assert japan_today(datetime(2026, 12, 20, 14, 59, tzinfo=UTC)) == date(2026, 12, 20)


def test_offers_a_command_that_gives_events_a_category_from_their_name(capsys):
    from info_pipeline.cli import main

    with pytest.raises(SystemExit) as excinfo:
        main(["classify-events", "--help"])
    assert excinfo.value.code == 0
    assert "カテゴリ" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["run", "check"])
def test_an_unknown_source_is_refused_before_anything_is_read_and_the_known_ones_are_named(capsys, command):
    from info_pipeline.cli import main

    with pytest.raises(SystemExit) as excinfo:
        main([command, "--source", "no-such-source"])
    assert excinfo.value.code == 2
    said = capsys.readouterr().err
    assert "no-such-source" in said and "yokohama-events" in said


def test_the_help_names_the_area_and_the_prefecture_whose_file_of_lots_is_needed(capsys):
    from info_pipeline.cli import main

    for arguments, expected in ((["--help"], "横浜・川崎について"), (["locate-places", "--help"], "神奈川県")):
        with pytest.raises(SystemExit):
            main(arguments)
        assert expected in capsys.readouterr().out
