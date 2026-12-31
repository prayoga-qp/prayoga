# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""The web platform counts days in UTC (prayoga_server.api.study.today: approvals valid today, reminders, retention).
The machine's local date differs from it for part of every day away from UTC - in India from 00:00 to 05:30, when
tests that built "today" with date.today() failed (test_classes_study, test_live_check; 21 Dec 2026). Neither the
server nor its tests may use the local date."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.dirname(HERE)
LOCAL = re.compile(r"\bdate\.today\(\)|\bdatetime\.today\(\)|\bdatetime\.now\(\)")


def test_no_local_dates():
    found = []
    for top in (HERE, os.path.join(SERVER, "prayoga_server")):
        for d, _, names in os.walk(top):
            for n in names:
                if n.endswith(".py") and n != os.path.basename(__file__):
                    with open(os.path.join(d, n), encoding="utf-8") as fh:
                        for i, line in enumerate(fh, 1):
                            if LOCAL.search(line):
                                found.append(f"{os.path.relpath(os.path.join(d, n), SERVER)}:{i}: {line.strip()}")
    assert not found, "use UTC (prayoga_server.api.study.today / models.utcnow):\n" + "\n".join(found)


def test_today_is_the_utc_date(monkeypatch):
    import datetime
    import time
    from prayoga_server.api.study import today
    if hasattr(time, "tzset"):                       # a zone 14 h ahead: the local date is often tomorrow's
        monkeypatch.setenv("TZ", "Etc/GMT-14")
        time.tzset()
    try:
        assert today() == datetime.datetime.now(datetime.timezone.utc).date()
    finally:
        monkeypatch.delenv("TZ", raising=False)
        if hasattr(time, "tzset"):
            time.tzset()
