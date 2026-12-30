import pytest

from info_pipeline.web_page import page_text, read_html

ROW = "<table><tr><th>住所</th><td>横浜市青葉区</td></tr></table>"


@pytest.mark.parametrize("encoding", ["utf-8", "shift_jis", "euc-jp"])
def test_reads_a_page_in_the_encoding_it_declares(encoding):
    page = f'<html><head><meta charset="{encoding}"></head><body>{ROW}</body></html>'.encode(encoding)
    assert read_html(page).th.get_text() == "住所"


def test_one_broken_byte_does_not_turn_the_rest_of_the_page_into_other_letters():
    page = f'<html><head><meta charset="utf-8"></head><body>{ROW}'.encode() + b"\xff\x00</body></html>"
    assert read_html(page).th.get_text() == "住所"


def test_reads_past_an_xml_declaration_and_control_characters():
    page = f'<?xml version="1.0" encoding="utf-8"?><html><body>\x0b{ROW}</body></html>'.encode()
    assert page_text(page).startswith("<html>")
    assert read_html(page).td.get_text() == "横浜市青葉区"
