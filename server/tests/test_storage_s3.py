# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The S3 backend against moto's in-memory S3 (skipped if moto is not installed)."""
import pytest

moto = pytest.importorskip("moto")


@pytest.fixture
def s3(env, monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    settings = env(PRAYOGA_STORAGE_BACKEND="s3", PRAYOGA_S3_BUCKET="prayoga-test", PRAYOGA_S3_REGION="ap-south-1",
                   PRAYOGA_S3_ACCESS_KEY="test", PRAYOGA_S3_SECRET_KEY="test")
    with moto.mock_aws():
        from prayoga_server.storage import S3Storage
        st = S3Storage(settings)
        st.ensure_bucket()
        yield st


def test_put_size_open_delete(s3, tmp_path):
    s3.put_bytes("u1/p/f/a.txt", b"hello")
    assert s3.size("u1/p/f/a.txt") == 5
    assert s3.get_bytes("u1/p/f/a.txt") == b"hello"
    p = tmp_path / "x.bin"
    s3.download_to("u1/p/f/a.txt", str(p))
    assert p.read_bytes() == b"hello"
    s3.delete("u1/p/f/a.txt")
    assert s3.size("u1/p/f/a.txt") is None


def test_upload_link_is_a_size_limited_post(s3):
    link = s3.upload_link("u1/p/f/b.xml", 1234, "application/xml")
    assert link["method"] == "POST" and "policy" in {k.lower() for k in link["fields"]}
    import base64
    import json
    policy = next(v for k, v in link["fields"].items() if k.lower() == "policy")
    conditions = json.loads(base64.b64decode(policy))["conditions"]
    assert ["content-length-range", 0, 1234] in conditions


def test_download_link(s3):
    s3.put_bytes("u1/p/f/c.txt", b"x")
    url = s3.download_link("u1/p/f/c.txt", "c.txt")
    assert "prayoga-test" in url and "response-content-disposition" in url.lower()
