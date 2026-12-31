# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""python -m prayoga_wb serve | status | version"""
import sys

from .server import main, refuse_forbidden

refuse_forbidden()               # also in the processes multiprocessing spawns from this module (Windows)
sys.exit(main())
