"""Production settings with debug forcibly disabled."""

import os

os.environ["DJANGO_DEBUG"] = "false"

from .base import *  # noqa: F401,F403,E402
