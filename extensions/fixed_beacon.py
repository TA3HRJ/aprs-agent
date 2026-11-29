"""
Fixed Beacon Extension
======================
Periodically sends a fixed position beacon to the APRS-IS network.

This tells other amateur radio operators and APRS applications where
your station is located, even if you have no radio connected.

The beacon format follows the APRS protocol standard for position reports.

Configuration fields in aprsconfig.toml:
  ssid              = Your callsign + SSID, e.g. "N0CALL-10"
  lat               = Latitude in APRS format: DDMM.MMN, e.g. "4100.00N"
  lon               = Longitude in APRS format: DDDMM.MME, e.g. "02900.00E"
  symbol_table      = '/' for primary table, '\\' for alternate table, or an
                      overlay (A-Z, 0-9) in place of '\\', e.g. 'I' with '&'
  symbol            = Symbol character, e.g. '-' (house), '>' (car)
  comment           = Short text shown on APRS maps
  beacon_interval_mins = How often to send, in minutes

Developed by TA3HX, TA3PKS & TA3EKM
"""
from __future__ import annotations


import asyncio
import re
import os
from typing import Optional

from . import Extension
from config import TOCALL


_LAT = re.compile(r"^([0-9 ]{2})([0-9 ]{2})\.[0-9 ]{2}[NS]$")
_LON = re.compile(r"^([0-9 ]{3})([0-9 ]{2})\.[0-9 ]{2}[EW]$")
_TABLE = re.compile(r"^[/\\A-Z0-9]$")
_SYMBOL = re.compile(r"^[!-~]$")


def _on_air(cfg: dict) -> dict:
    """The fields that change what goes out; `locator` only fills the form."""
    return {k: v for k, v in cfg.items() if k != "locator"}


class FixedBeacon(Extension):
    """
    Sends a fixed APRS position beacon on a configurable interval.

    Uses an asyncio Queue (own_writer) to send packets to APRS-IS
    without waiting for an incoming packet.
    """

    # How often the config file is looked at between beacons (a stat; the
    # file is parsed only when it changed).
    _FILE_CHECK_S = 30.0

    def __init__(self, config: dict, config_path: str = ""):
        self._config = config
        self._queue: Optional[asyncio.Queue] = None
        self._task_started = False
        self._validate()
        # The beacon reads its own section from the file again when the file
        # changes, and sends at once if the position, symbol, comment or
        # interval moved. Before this a saved position went on air only
        # after Stop and Start (F-2026-11-29-05).
        self._config_path = config_path
        self._mtime = self._stat()
        self.log(
            f"Fixed beacon initialized | ssid={config['ssid']} "
            f"| pos={config['lat']},{config['lon']} "
            f"| interval={config['beacon_interval_mins']} min"
        )

    def _validate(self, cfg: Optional[dict] = None) -> None:
        cfg = self._config if cfg is None else cfg
        if len(cfg.get("ssid", "")) > 9:
            raise ValueError("Fixed beacon: ssid cannot be longer than 9 characters")
        lat = cfg.get("lat", "")
        lon = cfg.get("lon", "")
        if len(lat) > 8:
            raise ValueError("Fixed beacon: lat cannot be longer than 8 characters")
        if len(lon) > 9:
            raise ValueError("Fixed beacon: lon cannot be longer than 9 characters")
        if not lat.endswith(("N", "S")):
            raise ValueError("Fixed beacon: lat must end with 'N' or 'S'")
        if not lon.endswith(("E", "W")):
            raise ValueError("Fixed beacon: lon must end with 'E' or 'W'")
        # The APRS form itself. Length and hemisphere alone let "38.4N" through
        # and on air, where no map can read it (F-2026-11-29-05). Spaces stand
        # for digits a station chooses not to give (position ambiguity).
        m1 = _LAT.match(lat)
        m2 = _LON.match(lon)
        if not m1:
            raise ValueError(f"Fixed beacon: lat {lat!r} is not DDMM.mmN/S")
        if not m2:
            raise ValueError(f"Fixed beacon: lon {lon!r} is not DDDMM.mmE/W")
        for (deg, mins), top, what in ((m1.groups(), 90, "lat"),
                                       (m2.groups(), 180, "lon")):
            d = int(deg.replace(" ", "0"))
            mn = int(mins.replace(" ", "0"))
            if mn >= 60 or d > top or (d == top and mn > 0):
                raise ValueError(f"Fixed beacon: {what} out of range")
        # The table character went on air as typed: a lower-case overlay or a
        # second character makes a packet no map draws (F-2026-11-29-06).
        tbl = cfg.get("symbol_table", "/")
        sym = cfg.get("symbol", "-")
        if not _TABLE.fullmatch(tbl):
            raise ValueError(f"Fixed beacon: symbol_table {tbl!r} is not "
                             "/, \\ or an overlay A-Z, 0-9")
        if not _SYMBOL.fullmatch(sym):
            raise ValueError(f"Fixed beacon: symbol {sym!r} is not one "
                             "printable character")

    @property
    def name(self) -> str:
        return "fixed_beacon"

    def set_own_writer(self, queue: asyncio.Queue) -> None:
        """Receive the outbound queue and start the beacon loop."""
        self._queue = queue
        if not self._task_started:
            # Held: a task nothing refers to can be collected mid-flight.
            self._beacon_task = asyncio.create_task(self._beacon_loop())
            self._task_started = True

    async def handle(self, line: str) -> Optional[bytes]:
        # Fixed beacon does not react to incoming packets
        return None

    def _stat(self) -> float:
        if not self._config_path:
            return 0.0
        try:
            return os.path.getmtime(self._config_path)
        except OSError:
            return 0.0

    def _reread(self) -> bool:
        """True when the file now holds a different, valid beacon section.

        A section that does not validate is reported and ignored: the beacon
        keeps sending what it sent, rather than a broken position.
        """
        m = self._stat()
        if not m or m == self._mtime:
            return False
        self._mtime = m
        try:
            import config as cfg_module
            fresh = (cfg_module.load_config(self._config_path)
                     .get("extensions", {}).get("fixed_beacon", {}))
            if not fresh or _on_air(fresh) == _on_air(self._config):
                # the locator is the form's display only; nothing to send
                self._config = fresh or self._config
                return False
            self._validate(fresh)
        except Exception as e:
            self.warn(f"config file changed but its beacon section is not "
                      f"usable, keeping the previous one: {e}")
            return False
        self._config = fresh
        self.log(f"settings read from the config file | "
                 f"pos={fresh.get('lat')},{fresh.get('lon')} "
                 f"| interval={fresh.get('beacon_interval_mins')} min")
        return True

    async def _wait(self, seconds: float) -> None:
        """Until the next beacon is due, or the file changed it."""
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while True:
            left = end - loop.time()
            if left <= 0:
                return
            await asyncio.sleep(min(left, self._FILE_CHECK_S)
                                if self._config_path else left)
            if self._reread():
                return

    async def _beacon_loop(self) -> None:
        """Send a beacon, then wait, then repeat forever."""
        while True:
            # AUDIT-2026-10-08 F1: one failed send used to end the loop for
            # the life of the process, with nothing said.
            try:
                if self._config.get("enabled", True):
                    await self._send_beacon()
                    await self._send_status()
            except Exception as e:
                self.error(f"beacon failed, next in {int(self._interval_s() // 60)} "
                           f"min: {type(e).__name__}: {e}")
            # read each time: the interval may have come from the file
            await self._wait(self._interval_s())

    def _interval_s(self) -> float:
        try:
            return max(1.0, float(self._config.get("beacon_interval_mins", 15))) * 60
        except (TypeError, ValueError):
            return 15 * 60.0

    async def _send_status(self) -> None:
        """Send this station's APRS status packet, if one is configured.

        A position report carries a comment; a status is a separate packet
        with a separate text, and aprs.fi shows both at once. Keeping them
        apart means the comment can say what the station is while the status
        says who runs it, instead of one field carrying both badly.

        The 62-character cap is the conventional limit for status text.
        """
        if self._queue is None:
            return
        text = (self._config.get("status_text") or "").strip()
        if not text:
            return
        ssid = self._config.get("ssid", "N0CALL-10").upper()
        packet = f"{ssid}>{TOCALL},TCPIP*:>{text[:62]}\r\n"
        await self._queue.put(packet.encode("utf-8"))
        self.log(f"status sent: {packet.strip()}")

    async def _send_beacon(self) -> None:
        """Build and enqueue one APRS position beacon packet."""
        if self._queue is None:
            return

        cfg = self._config
        ssid = cfg.get("ssid", "N0CALL-10").upper()
        lat = cfg.get("lat", "0000.00N")
        lon = cfg.get("lon", "00000.00E")
        symbol_table = cfg.get("symbol_table", "/")
        symbol = cfg.get("symbol", "-")
        comment = cfg.get("comment", "APRS-Agent")

        # APRS position beacon format:
        # SSID>APRAGT,TCPIP*,qAC,<login>:!LATTSTLONS COMMENT
        packet = (
            f"{ssid}>{TOCALL},TCPIP*:"
            f"!{lat}{symbol_table}{lon}{symbol}{comment}\r\n"
        )

        try:
            await self._queue.put(packet.encode("utf-8"))
            self.log(f"beacon sent: {packet.strip()}")
        except Exception as e:
            self.error(f"failed to enqueue beacon: {e}")
