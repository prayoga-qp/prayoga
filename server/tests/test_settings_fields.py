# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The root tests read config.Settings' fields from the source (tests/test_deploy_compose.py: the root CI job has no
pydantic-settings); here, with the server's packages, the list must be the imported class's, in order."""
import os
import sys

from conftest import ROOT


def test_the_source_list_is_the_class():
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from test_deploy_compose import settings_fields
    from prayoga_server.config import Settings
    assert settings_fields() == list(Settings.model_fields)
    assert len(settings_fields()) > 30
