"""Logging in with a username (ONB-100, ONB-103): a code is mailed only when somebody here has
the name, and nothing the caller sees tells whether somebody does.

``POST /api/login/start`` (applyverified.py) and ``POST /api/session`` (sessions.py) answer an
*ask* at once. Who has the name is looked up behind the answer, and the mail leaves from there.
The code step's answers to a code that is not right come from the ask's own count, the same for a
name somebody has and one nobody has; the register's own count (5 tries, 10 minutes) still guards
the real code. The limits are counted on the name as typed and on the key that asks, never on the
account behind the name.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from .events import Limiter
from .register import CODE_MINUTES, CODE_TRIES, CODE_WINDOW, CODES_PER_EMAIL, CODES_PER_KEY

log = logging.getLogger(__name__)

IN_BACKGROUND = True  # tests look at the mail right after the answer
LOOKUP_WAIT = 15.0  # how long the code step waits for a lookup that is still under way
PER_NAME = Limiter(CODES_PER_EMAIL, CODE_WINDOW * 60)
PER_KEY = Limiter(CODES_PER_KEY, CODE_WINDOW * 60)


def allowed(name: str, key: str) -> bool:
    """Whether KEY may ask for one more code for NAME now (both are counted)."""
    return PER_KEY.allow(key) and PER_NAME.allow(name)


class Ask:
    """One request for a code. FIND: who has the name, or None. SEND(who): mails the code."""

    def __init__(self, find: Callable[[], Any], send: Callable[[Any], None]) -> None:
        self.at = time.time()
        self.tries = 0
        self._who: Any = None
        self._looked = threading.Event()
        self._lock = threading.Lock()
        if IN_BACKGROUND:
            args = (find, send)
            threading.Thread(
                target=self._work, args=args, name="username-code", daemon=True
            ).start()
        else:
            self._work(find, send)

    def _work(self, find: Callable[[], Any], send: Callable[[Any], None]) -> None:
        try:
            try:
                self._who = find()
            finally:
                self._looked.set()  # the code step never waits for the mail: that would tell
            if self._who is not None:
                send(self._who)
        except Exception as exc:  # noqa: BLE001 — never a different answer for it
            log.warning("login by username: no code sent: %s", type(exc).__name__)

    def who(self) -> Any:
        self._looked.wait(LOOKUP_WAIT)
        return self._who

    def over(self) -> bool:
        return self.tries >= CODE_TRIES or time.time() - self.at > CODE_MINUTES * 60

    def wrong(self) -> int:
        """One more code that is not right: how many tries are left."""
        with self._lock:
            self.tries += 1
            return max(0, CODE_TRIES - self.tries)
