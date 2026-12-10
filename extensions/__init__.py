"""
APRS-Agent Extension System
===========================
Base class and registry for all extensions.

Developed by TA3HX, TA3PKS & TA3EKM
"""
from __future__ import annotations


import asyncio
import sys
import time
from abc import ABC, abstractmethod
from typing import Optional


class Extension(ABC):
    """
    Abstract base class for all APRS-Agent extensions.

    Each extension receives every APRS line from the server and can
    optionally return data to be sent back to the APRS-IS server.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """The display name of this extension."""
        pass

    @abstractmethod
    async def handle(self, line: str) -> Optional[bytes]:
        """
        Called for every line received from the APRS-IS server.

        Returns:
            bytes to send back to APRS-IS server, or None.
        """
        pass

    @property
    def is_spawnable(self) -> bool:
        """
        If True, handle() is run in a background task (fire-and-forget).
        Use this for extensions that never write back to the APRS server,
        such as the Logger and Twitter extensions.
        """
        return False

    def set_station_db(self, db) -> None:
        """Hand the extension the live station registry, if it wants one.

        Default is to ignore it. Only the AI gateway uses this, and only to
        answer a sender about their own callsign — the data is already public
        and already in this process, and refusing to read it just sent people
        to aprs.fi for a fact we were sitting on.
        """
        return None

    def set_event_recorder(self, fn) -> None:
        """Hand the extension a counter, fn(event_name, who), for the bridges'
        person-to-person traffic - what was refused and why, counted per day
        so abuse shows as numbers. The counts are names only; `who` (a
        callsign, or an address or chat masked by the caller) goes no further
        than the admin panel's in-memory list of recent refusals."""
        self._event_recorder = fn

    def count(self, event: str, who: str = "") -> None:
        fn = getattr(self, "_event_recorder", None)
        if fn is not None:
            try:
                fn(event, who)
            except Exception:
                pass

    def set_own_writer(self, queue: asyncio.Queue) -> None:
        """
        Called once at startup to give the extension a queue for sending
        packets to APRS-IS without waiting for an incoming packet first.
        Used by the Fixed Beacon extension.
        """
        pass

    # ── Applied while the agent runs (live_apply.py) ──────────────────
    # A Save in the web GUI used to need Stop and Start, which dropped the
    # APRS-IS connection and the run's counters to change one beacon field
    # (F-2026-11-29-05). Now an extension whose section changed is built
    # again beside the running one, takes over what must not restart from
    # zero, and the old one is closed.

    # What a rebuilt extension takes over from the one it replaces: message
    # numbers (a reused number is acked for the wrong message) and the
    # per-person rate windows (a Save must not reset an abuse limit).
    _carry: tuple = ("_msg_counter", "_sent_at")

    def reconfigure(self, config: dict) -> bool:
        """Take a new config section in place. False: build me again."""
        return False

    def adopt(self, old: "Extension") -> None:
        """Take over state from the instance this one replaces."""
        for attr in self._carry:
            if attr in vars(old):
                setattr(self, attr, getattr(old, attr))

    async def close(self) -> None:
        """Stop this instance's own background tasks.

        Every task an extension starts is held in an attribute (an unheld
        task can be collected mid-flight), or in a dict of them, so that is
        where they are found.
        """
        tasks = []
        for v in list(vars(self).values()):
            if isinstance(v, asyncio.Task):
                tasks.append(v)
            elif isinstance(v, dict):
                tasks += [t for t in list(v.values())
                          if isinstance(t, asyncio.Task)]
        tasks = [t for t in tasks if not t.done()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=5)

    # ── Did it work? ──────────────────────────────────────────────────
    # Class attributes, so an extension needs no constructor to have a
    # sane starting state; marking creates instance attributes.
    #
    # Kept deliberately small. The badge that reads this does not need to
    # become a monitor - it needs to stop saying "active" about a module
    # that has been raising on every message since breakfast.
    _health = "idle"          # idle | ok | error
    _health_note = ""         # operator-facing reason; never leaves /api/info
    _health_at = 0.0          # when the state last changed

    def mark_working(self) -> None:
        """The last thing asked of this extension was carried out.

        A refusal counts: a rate limiter turning somebody away is the module
        doing its job, and reporting that as a fault would train the operator
        to ignore the badge.
        """
        self._health = "ok"
        self._health_note = ""
        self._health_at = time.time()

    def mark_broken(self, why: str) -> None:
        """The last thing asked of this extension failed.

        Truncated, because the reason is written by whatever threw - an HTTP
        client's message can carry a URL, and this ends up in an API response.
        """
        self._health = "error"
        self._health_note = str(why)[:160]
        self._health_at = time.time()

    @property
    def health(self) -> dict:
        return {"state": self._health, "note": self._health_note,
                "at": self._health_at}

    def feed(self, msg: str) -> None:
        """A per-packet line: Live Log yes, journald no.

        Everything else an extension prints - startup, warnings, errors - is
        occasional and belongs in the journal. The packet feed is not: in
        World Mode it measured 310,328 of 319,051 journal lines an hour, ~47
        MB, which pushed journald's default 4 GB ring over in 16 hours and
        took every diagnostic line with it.

        Deliberately not log(): the distinction is volume, not severity, and
        it has to be visible at the call site.
        """
        print(f"\033[32m[{self.name}]\033[0m {msg}", file=sys.stderr)

    def log(self, msg: str) -> None:
        self._emit(f"\033[32m[{self.name}]\033[0m {msg}")

    def error(self, msg: str) -> None:
        self._emit(f"\033[31m[{self.name}]\033[0m {msg}")

    def warn(self, msg: str) -> None:
        self._emit(f"\033[33m[{self.name}]\033[0m {msg}")

    @staticmethod
    def _emit(line: str) -> None:
        # The Web GUI redirects sys.stderr to a queue feeding the browser's
        # Live Log for the whole time the agent runs, so a plain print() here
        # never reaches the real process stderr that journald captures.
        # Every extension logs through this method (init lines, RX/TX,
        # errors), so without this a server-side operator has no way to
        # confirm from journalctl whether e.g. AI Gateway actually
        # initialized after a config change — same gap already fixed for
        # the silence/prop watch loops in AgentManager._log_both.
        print(line, file=sys.stderr)
        if sys.stderr is not sys.__stderr__:
            print(line, file=sys.__stderr__)


class ExtensionRegistry:
    """
    Global registry that holds all active extensions and broadcasts
    incoming APRS lines to them.
    """

    _extensions: list[Extension] = []
    _tasks: set = set()

    @classmethod
    def register(cls, ext: Extension) -> None:
        """Add an extension to the registry."""
        ext.log("extension is being activated")
        cls._extensions.append(ext)

    @classmethod
    async def broadcast(cls, line: str, writer: asyncio.StreamWriter) -> bool:
        """
        Send an APRS line to all registered extensions.

        Spawnable extensions run in background tasks.
        Non-spawnable extensions may return data to write back to APRS-IS.

        Returns:
            False if writing to APRS-IS server failed (caller should reconnect).
        """
        for ext in cls._extensions:
            if ext.is_spawnable:
                # The loop keeps only a weak reference to a task; one that
                # waits (the gateway's lock, a model call) is held here
                task = asyncio.create_task(ext.handle(line))
                cls._tasks.add(task)
                task.add_done_callback(cls._tasks.discard)
            else:
                try:
                    result = await ext.handle(line)
                except Exception as e:
                    ext.error(f"unhandled exception in handle(): {e}")
                    # The one place every extension's failure passes through.
                    # v3.2.52 raised here on every message for most of a day
                    # and the interface reported the module active throughout.
                    ext.mark_broken(f"{type(e).__name__}: {e}")
                    result = None

                if result:
                    if not result.endswith(b"\n"):
                        result += b"\n"
                    print(
                        f"[{ext.name}] writing to APRS server:\n"
                        f"{result.decode('utf-8', errors='replace').strip()}\n-----",
                        file=sys.stderr,
                    )
                    try:
                        writer.write(result)
                        await writer.drain()
                    except Exception as e:
                        print(
                            f"Failed to write to APRS server: {e}", file=sys.stderr
                        )
                        return False
        return True

    @classmethod
    def set_own_writers(cls, queue: asyncio.Queue) -> None:
        """
        Pass the outbound queue to all extensions that need to send
        data to APRS-IS independently (e.g. Fixed Beacon).
        """
        for ext in cls._extensions:
            ext.set_own_writer(queue)

    @classmethod
    def replace(cls, exts: "list[Extension]") -> None:
        """Swap the whole set at once. A new list, not a mutation: a
        broadcast already walking the old list finishes on it."""
        cls._extensions = list(exts)

    @classmethod
    def clear(cls) -> None:
        """Reset registry (used when reconnecting)."""
        cls._extensions = []
