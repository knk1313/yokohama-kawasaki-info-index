import httpx
import pytest
import respx

from info_pipeline.storage import SupabaseStore


@respx.mock
@pytest.mark.parametrize(
    ("key", "bearer"),
    [("eyJold.service.role", "Bearer eyJold.service.role"), ("sb_secret_new", None)],
)
def test_a_new_secret_key_goes_only_in_the_apikey_header_and_an_old_one_in_both(key, bearer):
    route = respx.post("https://db.example/storage/v1/object/raw-documents/a/b.html").respond(200)
    with httpx.Client() as client:
        SupabaseStore(client, "https://db.example", key).put("a/b.html", b"x", "text/html")
    sent = route.calls.last.request.headers
    assert sent["apikey"] == key
    assert sent.get("authorization") == bearer
