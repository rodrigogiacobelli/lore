"""Migration v7 -> v8: the ``agent`` ``mission_type`` token becomes ``subagent``.

Until v8 every seeded doctrine and skill used ``agent`` for a mission handed to
a worker subagent. From v8 the shipped vocabulary says who does a mission:
``agent`` is done by the agent running the doctrine itself, ``subagent`` is
handed to a subagent (``decisions-043``). A mission stored before v8 was typed
``agent`` under the old meaning, and the seeded doctrine it points at now types
the same mission ``subagent``, so the stored token is rewritten to keep the
mission meaning what it meant when it was created.

No column changes. That one ``UPDATE`` is the only code anywhere that reads the
token: ``mission_type`` is stored and exposed, never interpreted
(``decisions-004``).
"""

import sqlite3


def migrate(conn: sqlite3.Connection) -> None:
    """Rewrite the token."""
    conn.execute("UPDATE missions SET mission_type = 'subagent' WHERE mission_type = 'agent'")
