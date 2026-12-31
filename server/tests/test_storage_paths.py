# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""LocalStorage keys stay inside the storage folder; a key on another drive is refused as an invalid key (os.path.commonpath
raises ValueError for paths on different Windows drives - that must not become a server error)."""
import os

import pytest

from prayoga_server import storage as S


class Settings:
    pass


def test_keys_inside_and_outside(tmp_path):
    st = S.LocalStorage(str(tmp_path / "files"), Settings())
    assert st.path("a/b.bin") == os.path.join(str(tmp_path / "files"), "a", "b.bin")
    for bad in ("../x", "a/../../x", str(tmp_path / "elsewhere")):
        with pytest.raises(S.StorageError, match="invalid storage key"):
            st.path(bad)
    if os.name == "nt":
        other = "D:\\x" if os.path.splitdrive(str(tmp_path))[0].upper() != "D:" else "C:\\x"
        with pytest.raises(S.StorageError, match="invalid storage key"):
            st.path(other)


def test_another_drive_is_not_inside(monkeypatch, tmp_path):
    assert S._inside(str(tmp_path / "a"), str(tmp_path)) and not S._inside(str(tmp_path), str(tmp_path / "a"))

    def raises(paths):
        raise ValueError("Paths don't have the same drive")
    monkeypatch.setattr(os.path, "commonpath", raises)
    assert not S._inside(str(tmp_path / "a"), str(tmp_path))
    st = S.LocalStorage(str(tmp_path / "files"), Settings())
    with pytest.raises(S.StorageError, match="invalid storage key"):
        st.path("a/b.bin")
