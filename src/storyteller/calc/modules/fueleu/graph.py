"""Compatibility shim: graph rendering now lives in :mod:`storyteller.tracecalc.graph`."""

from storyteller.tracecalc.graph import *  # noqa: F401,F403
from storyteller.tracecalc.graph import to_dot, to_html, to_mermaid  # noqa: F401
