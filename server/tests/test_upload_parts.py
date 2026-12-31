# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Large uploads in parts (resumable): reserve with parts, a link per part, parts in any order and sent again,
the list of what arrived (resume after a break), complete refuses missing or short parts, then joins them; a part
larger than its share is refused; deleting the pending file removes its parts. Local storage through the API; S3
through moto (multipart upload found again by its key)."""
import pytest

from prayoga_server import storage as ST

PART = 1000                                       # a small part size so tests stay small


@pytest.fixture
def small_parts(monkeypatch):
    monkeypatch.setattr(ST, "PART_SIZE", PART)


def _project(client, h):
    return client.post("/api/projects", headers=h, json={"name": "parts", "product": "wannier"}).json()["id"]


def _put(client, link, data):
    return client.put(link["url"].replace("http://testserver", ""), content=data, headers=link["headers"])


def test_parts_any_order_resume_and_join(client, alice, small_parts):
    pid = _project(client, alice)
    data = bytes(range(256)) * 13                                   # 3328 bytes: parts of 1000, 1000, 1000, 328
    r = client.post(f"/api/projects/{pid}/files", headers=alice,
                    json={"name": "big.zip", "size": len(data), "parts": True})
    assert r.status_code == 201, r.text
    up, fid = r.json()["upload"], r.json()["file"]["id"]
    assert up == {"method": "parts", "part_size": PART, "count": 4, "received": {}}
    chunk = lambda n: data[(n - 1) * PART: n * PART]  # noqa: E731
    for n in (3, 1):                                                # out of order; then "the connection broke"
        link = client.post(f"/api/files/{fid}/parts/{n}", headers=alice).json()
        assert _put(client, link, chunk(n)).status_code == 200
    got = client.get(f"/api/files/{fid}/parts", headers=alice).json()
    assert got["received"] == {"1": PART, "3": PART}
    c = client.post(f"/api/files/{fid}/complete", headers=alice)
    assert c.status_code == 409 and c.json()["detail"]["missing"] == [2, 4]
    link = client.post(f"/api/files/{fid}/parts/4", headers=alice).json()
    assert _put(client, link, chunk(4) + b"x").status_code == 413          # more than its share
    assert _put(client, link, chunk(4)[:-1]).status_code == 200             # short: complete must refuse
    assert client.post(f"/api/files/{fid}/complete", headers=alice).json()["detail"]["missing"] == [2, 4]
    for n in (2, 4):                                                   # resume: send what is missing (4 again)
        assert _put(client, client.post(f"/api/files/{fid}/parts/{n}", headers=alice).json(), chunk(n)).status_code == 200
    done = client.post(f"/api/files/{fid}/complete", headers=alice)
    assert done.status_code == 200 and done.json()["status"] == "ready" and done.json()["size"] == len(data)
    assert client.get(f"/api/files/{fid}/download", headers=alice).content == data
    assert client.post(f"/api/files/{fid}/parts/1", headers=alice).status_code == 409   # complete: no more parts
    assert ST.get_storage().parts(_key(client, alice, fid)) == {}


def _key(client, h, fid):
    from prayoga_server import db as D
    from prayoga_server.models import StoredFile
    with D.session_factory()() as s:
        return s.get(StoredFile, fid).key


def test_part_numbers_limits_and_cleanup(client, alice, login, small_parts):
    pid = _project(client, alice)
    r = client.post(f"/api/projects/{pid}/files", headers=alice, json={"name": "b.bin", "size": 2500, "parts": True})
    fid = r.json()["file"]["id"]
    assert client.post(f"/api/files/{fid}/parts/0", headers=alice).status_code == 422
    assert client.post(f"/api/files/{fid}/parts/4", headers=alice).status_code == 422
    bob = login("bob@example.org")
    assert client.post(f"/api/files/{fid}/parts/1", headers=bob).status_code == 404
    assert client.get(f"/api/files/{fid}/parts", headers=bob).status_code == 404
    _put(client, client.post(f"/api/files/{fid}/parts/1", headers=alice).json(), b"a" * PART)
    key = _key(client, alice, fid)
    assert ST.get_storage().parts(key) == {1: PART}
    assert client.delete(f"/api/files/{fid}", headers=alice).status_code == 200
    assert ST.get_storage().parts(key) == {}
    # the plan's single-upload size limit applies to uploads in parts too
    big = client.post(f"/api/projects/{pid}/files", headers=alice, json={"name": "c.bin", "size": 10 ** 12, "parts": True})
    assert big.status_code in (402, 403, 413, 422) and "upload" in big.text.lower()


def test_whole_file_links_still_work(client, alice):
    from conftest import upload
    pid = _project(client, alice)
    f = upload(client, alice, pid, data=b"y" * 50)
    assert f.json()["status"] == "ready"


def test_s3_multipart(env, monkeypatch):
    moto = pytest.importorskip("moto")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    settings = env(PRAYOGA_STORAGE_BACKEND="s3", PRAYOGA_S3_BUCKET="prayoga-test", PRAYOGA_S3_REGION="ap-south-1",
                   PRAYOGA_S3_ACCESS_KEY="test", PRAYOGA_S3_SECRET_KEY="test")
    with moto.mock_aws():
        import requests
        st = ST.S3Storage(settings)
        st.ensure_bucket()
        key, size, ps = "u1/p/f/big.bin", 12 * 1024 * 1024 + 7, 5 * 1024 * 1024        # S3: parts of 5 MB at least
        monkeypatch.setattr(ST, "PART_SIZE", ps)
        data = bytes(range(256)) * (size // 256) + b"x" * (size % 256)
        st.begin_parts(key, "application/zip")
        st.begin_parts(key, "application/zip")                    # again (a resumed page): the same upload
        assert len(st._upload_ids(key)) == 1
        n = ST.part_count(size)
        for i in (3, 1, 2):
            link = st.part_link(key, i, ST.part_bytes(size, i), "application/zip")
            assert link["method"] == "PUT" and "uploadId" in link["url"]
            r = requests.put(link["url"], data=data[(i - 1) * ps: i * ps])
            assert r.status_code == 200, r.text
        assert st.parts(key) == {1: ps, 2: ps, 3: size - 2 * ps}
        st.finish_parts(key, n)
        assert st.size(key) == size and st.get_bytes(key) == data
        st.begin_parts("u1/p/f/other.bin", "application/zip")
        st.delete("u1/p/f/other.bin")                              # aborts the pending multipart upload
        assert st._upload_ids("u1/p/f/other.bin") == []
