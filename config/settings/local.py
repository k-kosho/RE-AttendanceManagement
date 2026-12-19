"""Local development settings; environment variables can override defaults."""

import os

os.environ.setdefault("DJANGO_DEBUG", "true")

from .base import *  # noqa: F401,F403,E402
