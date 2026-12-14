"""
Minimal local telemetry (atel-style).

Events are stored in .atel/events.sqlite.
Never commit the database; never dump raw logs into a model context.
Query via the CLI helpers or the Python API.
"""

from .core import init_db, record_event, query_events, actions, timeline

__all__ = ["init_db", "record_event", "query_events", "actions", "timeline"]
