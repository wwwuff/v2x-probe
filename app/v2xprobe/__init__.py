# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
import os
import sys

__version__ = "0.3.3"
__firmware__ = "0.1.5"      # dazu passende Fassung am Modul
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
