# -*- coding: utf-8 -*-
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2025-2026 Shodanki
"""
5.4.0 (threat warning): what the journal tells about an attack that is coming
or under way - pure, read only, no EDMC, no Tk, no network. The plugin and the
FIS import this one module, so both read the same signs.

Two levels: 2 "pre-warning" (amber: a pirate scans, hunts, demands, or a
bounty hunter turns hostile) and 3 "attack" (red: interdicted, shot at,
shields down). This part holds the signs: message symbols, who sends, the
system security, the ship size class and the rough danger estimate. The
estimate always carries its reasons and "without guarantee".

view() turns a Watch snapshot into the warning's lines; msg() texts are English
templates that the FIS translates part by part. view() compares "now" with
journal timestamps, so callers pass journal time (the last event's time plus the
time since it was read), never the raw wall clock.
"""
from typing import Any, Dict, List, Optional, Tuple

if __package__:
    from .refuel import SHIP_PAD
else:                                      # run on its own / from the FIS
    from refuel import SHIP_PAD  # type: ignore

QUIET_S = 60.0          # an encounter ends this long after the last hit
FIGHT_QUIET_S = 300.0   # ... while the game plays combat music (19.12.2026: hits came 60-265 s apart)
KEEP_CLOSED = 20        # closed encounters that are kept
REJOIN_S = 300.0        # a hit this soon after a quiet close belongs to the same encounter
ATTACKERS_MAX = 12      # attackers kept per encounter (the oldest is dropped)
LINE_MAX = 44           # width of an overlay line; only the name is cut

# (symbol prefix, message key) of a pirate's threat; matched on the symbol
PRE: Tuple[Tuple[str, str], ...] = (
    ("$Pirate_OnStartScanCargo", "pre_scan"),
    ("$Pirate_HunterHostileSC", "pre_hunt"),
    ("$Pirate_StartInterdiction", "pre_interdict"),
    ("$Pirate_OnDeclarePiracyAttack", "pre_declare"),
    ("$Pirate_UnprovokedAttack", "pre_declare"),
    ("$Pirate_Threaten", "pre_demand"),
    ("$Pirate_Reminder", "pre_demand"),
)
# a pirate that lets the commander go
STAND_DOWN: Tuple[str, ...] = (
    "$Pirate_OnNoCargoFound",
    "$Pirate_LargeCargoIgnoreThreat",
    "$Pirate_OnSatisfactoryCargoDropped",
)
# the police is on its way (help)
POLICE_COMING: Tuple[str, ...] = (
    "$Police_ArriveInvestigate",
    "$Police_ArrivedAtInvestigationLocation",
    "$Police_StartPatrol",
)
# a sender that is police, military or security is never an attacker
AUTHORITY_FROM: Tuple[str, ...] = ("$ShipName_Police_", "$ShipName_Military_", "$ShipName_PowersSecurity")

RANKS: Tuple[str, ...] = ("Harmless", "Mostly Harmless", "Novice", "Competent", "Expert", "Master",
                          "Dangerous", "Deadly", "Elite")

# the same prefixes in lower case: Frontier writes the case inconsistently, so everything is compared lower
_PRE_L = tuple((p.lower(), k) for p, k in PRE)
_DOWN_L = tuple(p.lower() for p in STAND_DOWN)
_POLICE_L = tuple(p.lower() for p in POLICE_COMING)
_AUTH_L = tuple(p.lower() for p in AUTHORITY_FROM)
_BOUNTY = "$bountyhunter_"
_BOUNTY_HOSTILE = ("hostile", "attack", "interdict")


def symbol(message: Any) -> str:
    """The message symbol without its number, arguments and ';'."""
    if not isinstance(message, str):
        return ""
    s = message.split(":#", 1)[0].rstrip(";").rstrip("0123456789")
    return s


def _from_authority(sender: Any) -> bool:
    return isinstance(sender, str) and sender.lower().startswith(_AUTH_L)


def authority_stop(e: Dict[str, Any]) -> bool:
    """19.12.2026: an interdiction by police, military or security (an NPC, e.g. "System Defence Force") is a
    stop for a cargo scan, no attack - it opened a level-3 encounter before."""
    return not e.get("IsPlayer") and _from_authority(e.get("Interdictor"))


def _prefixed(sym: str, prefixes: Tuple[str, ...]) -> bool:
    return sym.lower().startswith(prefixes)


def sign_of(e: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """The sign a ReceiveText gives: ("pre", msg_key), ("down", ""), ("police", "") or None."""
    if not isinstance(e, dict) or e.get("event") != "ReceiveText" or str(e.get("Channel")).lower() != "npc":
        return None
    sym = symbol(e.get("Message")).lower()
    if not sym:
        return None
    if _prefixed(sym, _POLICE_L):
        return ("police", "")
    if _from_authority(e.get("From")):
        return None
    if _prefixed(sym, _DOWN_L):
        return ("down", "")
    for prefix, key in _PRE_L:
        if sym.startswith(prefix):
            return ("pre", key)
    if sym.startswith(_BOUNTY) and any(w in sym for w in _BOUNTY_HOSTILE):
        return ("pre", "pre_bounty")
    return None


def kind_of(pilot_key: Any = None, is_player: Any = None) -> Optional[str]:
    """"player" or "npc" from IsPlayer (wins) or the pilot's name key; None when unknown."""
    if isinstance(is_player, bool):
        return "player" if is_player else "npc"
    if isinstance(pilot_key, str):
        low = pilot_key.lower()
        if low.startswith("$cmdr_decorate"):
            return "player"
        if low.startswith("$npc_name_decorate"):
            return "npc"
    return None


def security_of(raw: Any) -> str:
    """high, medium, low, alone (anarchy / criminal) or unknown, from a SystemSecurity symbol."""
    if not isinstance(raw, str):
        return "unknown"
    low = raw.lower()
    if "anarchy" in low or "_criminal" in low:
        return "alone"
    for tail in ("high", "medium", "low"):
        if low.endswith("_%s;" % tail):
            return tail
    return "unknown"


def mode_of(raw: Any) -> Optional[str]:
    """J1 (5.6.0): LoadGame's GameMode ("Open", "Solo", "Group") as "open", "solo" or "group"; None when unknown."""
    low = raw.strip().lower() if isinstance(raw, str) else ""
    return low if low in ("open", "solo", "group") else None


def size_of(ship_key: Any) -> Optional[str]:
    """The ship's pad size S/M/L from the journal symbol; None for an unknown type."""
    if not isinstance(ship_key, str):
        return None
    return SHIP_PAD.get(ship_key.strip().lower())


def rank_index(rank: Any) -> Optional[int]:
    """Index 0-8 of a PilotRank word or an integer CombatRank; None when unknown."""
    if isinstance(rank, bool):
        return None
    if isinstance(rank, int):
        return rank if 0 <= rank < len(RANKS) else None
    if isinstance(rank, str):
        low = [r.lower() for r in RANKS]
        return low.index(rank.strip().lower()) if rank.strip().lower() in low else None
    return None


def _rank_points(idx: int) -> int:
    return 3 if idx >= 7 else 2 if idx >= 5 else 1 if idx >= 3 else 0


def _attacker_points(a: Dict[str, Any]) -> Tuple[int, List[str], List[Dict[str, Any]]]:
    """Points and reasons of one attacker."""
    pts = 0
    why: List[str] = []
    args: List[Dict[str, Any]] = []
    if a.get("kind") == "player":
        pts += 2
        why.append("why_player")
        args.append({})
    idx = rank_index(a.get("rank"))
    if idx is None:
        why.append("why_rank_unknown")
        args.append({})
    else:
        p = _rank_points(idx)
        if p:
            pts += p
            why.append("why_rank")
            args.append({"rank": RANKS[idx]})
    size = size_of(a.get("ship_key") or a.get("ship"))
    if size is None:
        why.append("why_ship_unknown")
        args.append({})
    elif size in ("M", "L"):
        pts += 1 if size == "M" else 2
        why.append("why_size_%s" % size.lower())
        args.append({})
    return pts, why, args


def danger(attackers: Optional[List[Dict[str, Any]]], shields_up: Optional[bool],
           hull: Optional[float]) -> Dict[str, Any]:
    """Rough danger of an attack: {"level", "score", "why": [MSG keys], "args": [one dict per reason]}."""
    attackers = [a for a in (attackers or []) if isinstance(a, dict)]
    if attackers:
        best = max((_attacker_points(a) for a in attackers), key=lambda t: t[0])
    else:
        best = _attacker_points({})
    score, why, args = best[0], list(best[1]), list(best[2])
    if shields_up is False:
        score += 1
        why.append("why_shields")
        args.append({})
    if isinstance(hull, (int, float)) and not isinstance(hull, bool) and hull < 0.6:
        score += 2 if hull < 0.3 else 1
        why.append("why_hull")
        args.append({"hullpct": int(round(hull * 100))})
    if len(attackers) >= 2:
        score += 1
        why.append("why_many")
        args.append({"n": len(attackers)})
    level = "low" if score <= 1 else "medium" if score <= 3 else "high"
    return {"level": level, "score": score, "why": why, "args": args}


# ---------------------------------------------------------------- the encounter

EVENTS: Tuple[str, ...] = (
    "ReceiveText", "Interdicted", "EscapeInterdiction", "UnderAttack", "ShieldState", "HullDamage",
    "ShipTargeted", "FSDJump", "Location", "CarrierJump", "Docked", "Died", "LoadGame", "Shutdown",
    "Repair", "RepairAll", "Loadout", "Undocked", "Music", "RepairDrone",
)

_STATUS_DOCKED, _STATUS_LANDED, _STATUS_SHIELDS, _STATUS_SRV = 1, 2, 8, 1 << 26
_STATUS_SHIP = (1 << 24) | (1 << 25)         # InMainShip, InFighter


def _name_of(raw: Any, localised: Any = None) -> str:
    """A pilot's name: the one inside a $..._decorate key, else the localised text, else the plain text."""
    if isinstance(raw, str) and "#name=" in raw:
        key = raw.split("#name=", 1)[1].split(";", 1)[0].strip()
        if key:
            return key
    if isinstance(localised, str) and localised.strip():
        return localised.strip()
    if isinstance(raw, str) and not raw.startswith("$"):
        return raw.strip()
    return ""


def _ship_name(e: Dict[str, Any]) -> Optional[str]:
    loc = e.get("Ship_Localised")
    if isinstance(loc, str) and loc.strip():
        return loc.strip()
    key = e.get("Ship")
    return key.replace("_", " ").title() if isinstance(key, str) and key else None


def _copy_enc(enc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(enc)
    out["attackers"] = {k: dict(v) for k, v in list(enc["attackers"].items())}   # a copy: a worker may read it
    return out


def quiet_s(enc: Dict[str, Any]) -> float:
    """How long an encounter waits for the next hit: longer while the game plays combat music."""
    return FIGHT_QUIET_S if enc.get("fight") else QUIET_S


def _outcome(enc: Dict[str, Any]) -> str:
    if enc.get("kills"):
        return "won"
    return "damaged" if enc.get("damaged") else "escaped"


def _last_attacker(enc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    best = None
    for a in enc["attackers"].values():
        if best is None or a["t"] >= best["t"]:
            best = a
    return best


def _closed_line(enc: Dict[str, Any], quiet_end: Optional[float] = None) -> Dict[str, Any]:
    """One history line: the encounter plus who, kind, ship and rank of its latest attacker."""
    out = _copy_enc(enc)
    if out["outcome"] is None:
        out["outcome"] = _outcome(out)
        out["end"] = quiet_end
    a = _last_attacker(out)
    out["who"] = a["name"] if a else None
    out["kind"] = a["kind"] if a else None
    out["ship"] = a["ship"] if a else None
    out["rank"] = a["rank"] if a else None
    return out


def history(snap: Optional[Dict[str, Any]], now: float) -> List[Dict[str, Any]]:
    """The closed level-3 encounters, newest first; an open level-3 one quiet for QUIET_S counts as closed."""
    if not isinstance(snap, dict):
        return []
    lines = [_closed_line(c) for c in snap.get("closed") or []]
    o = snap.get("open")
    if isinstance(o, dict) and o.get("level") == 3 and now - o["last"] >= quiet_s(o):
        lines.append(_closed_line(o, o["last"] + quiet_s(o)))
    lines.reverse()
    return lines[:KEEP_CLOSED]


def repairs_hull(e: Dict[str, Any]) -> bool:
    """RepairAll, or a Repair that names the hull: its Items list, or the single Item older journals
    write (audit 5.5.1 F-1: a Repair without Items is no repair of the hull)."""
    if e.get("event") == "RepairAll":
        return True
    items = e.get("Items")
    if not isinstance(items, list):
        items = [e.get("Item")]
    return any(str(i).casefold() in ("hull", "all") for i in items if i)


class Watch:
    """The state machine: feeds on journal events, keeps one open encounter and the closed ones."""

    def __init__(self) -> None:
        self.system: Optional[str] = None
        self.security = "unknown"
        self.mode: Optional[str] = None                   # J1 (5.6.0): "solo", "group", "open" from LoadGame
        self.shields_up: Optional[bool] = None
        self.hull: Optional[float] = None
        self.hull_t: Optional[float] = None               # when the game wrote it
        self.hull_old = False                             # shields down or limpets since: only the last known value
        self._open: Optional[Dict[str, Any]] = None
        self._closed: List[Dict[str, Any]] = []
        self._await: Optional[Dict[str, Any]] = None     # closed encounter that waits for its repair cost
        self.docked = False
        self._rejoin: Optional[Dict[str, Any]] = None     # the encounter a quiet close just ended
        self._rejoin_end = 0.0
        self._sign_t: Optional[float] = None              # time of the last hostile sign (FR3)
        self.fight = False                                # the game plays combat music now
        self._rev = 0

    # ---- the encounter
    def _touch(self) -> None:
        self._rev += 1

    def _begin(self, t: float, level: int, pre: Optional[str]) -> Dict[str, Any]:
        self._await = None
        self._open = {"start": t, "last": t, "level": level, "system": self.system, "security": self.security,
                      "police": False, "attackers": {}, "anon": False, "damaged": False, "escaped": False,
                      "outcome": None, "end": None, "cost": None, "pre": pre, "kills": 0,
                      "fight": self.fight}
        self._touch()
        return self._open

    def _reopen(self, t: float) -> Optional[Dict[str, Any]]:
        enc = self._rejoin
        if enc is None or enc["system"] != self.system or t - self._rejoin_end > REJOIN_S:
            return None
        self._rejoin = None
        if enc in self._closed:
            self._closed.remove(enc)
        self._await = None
        enc["end"] = None
        enc["outcome"] = None
        enc["fight"] = self.fight
        self._open = enc
        return enc

    def _hit(self, t: float, level: int, pre: Optional[str] = None) -> Dict[str, Any]:
        enc = self._open or self._reopen(t) or self._begin(t, level, pre)
        enc["last"] = max(enc["last"], t)
        if level > enc["level"]:
            enc["level"] = level
        if pre:
            enc["pre"] = pre
        self._touch()
        return enc

    def _close(self, t: float, outcome: Optional[str] = None, quiet: bool = False) -> None:
        enc = self._open
        if not quiet:
            self._rejoin, self._rejoin_end = None, 0.0     # no later hit rejoins an encounter this ended
        if enc is None:
            return
        self._open = None
        if quiet:
            self._rejoin, self._rejoin_end = enc, t
        self._touch()
        if enc["level"] < 3:
            return
        enc["end"] = max(t, enc["last"])
        enc["outcome"] = outcome or _outcome(enc)
        self._closed.append(enc)
        del self._closed[:-KEEP_CLOSED]
        self._await = enc if enc["outcome"] != "destroyed" else None

    def _attacker(self, enc: Dict[str, Any], name: str, kind: Optional[str], t: float) -> Dict[str, Any]:
        att = enc["attackers"].get(name.casefold())
        if att is None:
            if len(enc["attackers"]) >= ATTACKERS_MAX:
                oldest = min(enc["attackers"], key=lambda k: enc["attackers"][k]["t"])
                del enc["attackers"][oldest]
            att = {"name": name, "kind": kind, "ship": None, "ship_key": None, "rank": None, "t": t, "down": False,
                   "killed": False}
            enc["attackers"][name.casefold()] = att
        att["t"] = max(att["t"], t)
        att["down"] = False
        if kind:
            att["kind"] = kind
        return att

    def _quiet(self, t: float) -> None:
        enc = self._open
        if enc is not None and t - enc["last"] >= quiet_s(enc):
            self._close(enc["last"] + quiet_s(enc), quiet=True)

    # ---- handlers, one per event
    def _on_text(self, e: Dict[str, Any], t: float) -> None:
        sign = sign_of(e)
        if sign is None:
            return
        kind, key = sign
        if kind == "police":
            enc = self._open
            if enc is not None and enc["system"] == self.system and not enc["police"]:
                enc["police"] = True
                self._touch()
        elif kind == "down":
            self._stand_down(e, t)
        else:
            self._sign_t = t
            enc = self._hit(t, 2, key)
            name = _name_of(e.get("From"), e.get("From_Localised"))
            if name:
                self._attacker(enc, name, kind_of(e.get("From")) or "npc", t)

    def _stand_down(self, e: Dict[str, Any], t: float) -> None:
        enc = self._open
        name = _name_of(e.get("From"), e.get("From_Localised"))
        att = enc["attackers"].get(name.casefold()) if enc is not None and name else None
        if att is None or att["down"]:
            return
        att["down"] = True
        self._touch()
        if enc["level"] == 2 and all(a["down"] for a in enc["attackers"].values()):
            self._close(t)

    def _interdictor(self, e: Dict[str, Any], t: float, escaped: bool) -> None:
        if authority_stop(e):
            return
        self._sign_t = t
        enc = self._hit(t, 3)
        enc["escaped"] = enc["escaped"] or escaped
        name = _name_of(e.get("Interdictor"), e.get("Interdictor_Localised"))
        if not name:
            return
        att = self._attacker(enc, name, kind_of(None, e.get("IsPlayer")), t)
        rank = e.get("CombatRank")
        if rank_index(rank) is not None:
            att["rank"] = rank

    def _on_interdicted(self, e: Dict[str, Any], t: float) -> None:
        self._interdictor(e, t, False)

    def _on_escape(self, e: Dict[str, Any], t: float) -> None:
        self._interdictor(e, t, True)

    def _on_under_attack(self, e: Dict[str, Any], t: float) -> None:
        target = e.get("Target")
        if target is not None and not (isinstance(target, str) and target.strip().casefold() == "you"):
            return
        self._sign_t = t
        enc = self._hit(t, 3)
        if not enc["attackers"]:
            enc["anon"] = True

    def _on_shield_state(self, e: Dict[str, Any], t: float) -> None:
        up = e.get("ShieldsUp")
        if not isinstance(up, bool):
            return
        self._set_shields(up)
        if up or self.docked:
            return
        self._hull_aged()
        # FR3: a lone shield drop (AFMU repair, liftoff, a bump) is no attack; it only raises an open
        # encounter, or opens one when a hostile sign came within QUIET_S before it
        signed = self._sign_t is not None and t - self._sign_t <= QUIET_S
        if self._open is not None or signed:
            self._hit(t, 3)["damaged"] = True

    def _set_shields(self, up: bool) -> None:
        if self.shields_up != up:
            self.shields_up = up
            if self._open is not None:
                self._touch()

    def _set_hull(self, health: Any, t: float) -> None:
        if isinstance(health, (int, float)) and not isinstance(health, bool):
            changed = self.hull != health or self.hull_old
            self.hull, self.hull_t, self.hull_old = float(health), t, False
            if changed and self._open is not None:
                self._touch()

    def _hull_aged(self) -> None:
        """19.12.2026: the game may write no HullDamage for a whole fight - after shields down or repair
        limpets the hull is only the last known value."""
        if self.hull is not None and not self.hull_old:
            self.hull_old = True
            if self._open is not None:
                self._touch()

    def _on_limpets(self, e: Dict[str, Any], t: float) -> None:
        self._hull_aged()

    def _on_hull(self, e: Dict[str, Any], t: float) -> None:
        if not e.get("PlayerPilot") or e.get("Fighter"):
            return
        self._set_hull(e.get("Health"), t)
        enc = self._open
        if enc is not None and not self.docked:
            enc["last"] = max(enc["last"], t)
            enc["damaged"] = True
            self._touch()

    def _on_loadout(self, e: Dict[str, Any], t: float) -> None:
        self._set_hull(e.get("HullHealth"), t)

    def _on_target(self, e: Dict[str, Any], t: float) -> None:
        enc = self._open
        name = _name_of(e.get("PilotName"), e.get("PilotName_Localised"))
        att = enc["attackers"].get(name.casefold()) if enc is not None and name else None
        if att is None:
            return
        before = dict(att)
        key = e.get("Ship")
        if isinstance(key, str) and key:
            att["ship_key"] = key.lower()
            att["ship"] = _ship_name(e)
        if rank_index(e.get("PilotRank")) is not None:
            att["rank"] = e["PilotRank"]
        att["kind"] = att["kind"] or kind_of(e.get("PilotName"))
        if att != before:
            self._touch()

    def _set_system(self, e: Dict[str, Any], t: float) -> None:
        name = e.get("StarSystem")
        self.system = name if isinstance(name, str) else None
        self.security = security_of(e.get("SystemSecurity"))
        if isinstance(e.get("Docked"), bool):
            self.docked = e["Docked"]
        self._touch()

    def _on_jump(self, e: Dict[str, Any], t: float) -> None:
        self._close(t)
        self._set_system(e, t)

    def _on_died(self, e: Dict[str, Any], t: float) -> None:
        enc = self._rejoin
        if self._open is None and enc is not None and enc["system"] == self.system and enc in self._closed \
                and t - self._rejoin_end <= REJOIN_S:
            enc["outcome"] = "destroyed"
            self._touch()
        self._close(t, "destroyed")
        self._rejoin = None
        self._await = None

    def _kill_enc(self, t: float) -> Optional[Dict[str, Any]]:
        """The level-3 encounter a kill belongs to: the open one, or the one a quiet close just ended here."""
        enc = self._open
        if enc is None:
            enc = self._rejoin
            if enc is None or enc["system"] != self.system or enc not in self._closed \
                    or t - self._rejoin_end > REJOIN_S:
                return None
        return enc if enc["level"] >= 3 and enc["outcome"] != "destroyed" else None

    def _on_kill(self, e: Dict[str, Any], t: float) -> None:
        """Bounty, FactionKillBond, PVPKill: the commander destroyed a ship. It is the encounter's kill when it
        names one of its attackers, names no one, or the encounter has no living named attacker."""
        enc = self._kill_enc(t)
        if enc is None:
            return
        pvp = "Victim" in e
        name = _name_of(e.get("Victim") if pvp else e.get("PilotName"), None if pvp else e.get("PilotName_Localised"))
        att = enc["attackers"].get(name.casefold()) if name else None
        if att is None and name:
            if any(not a.get("killed") for a in enc["attackers"].values()):
                return                          # a bystander, not the named attacker
            att = self._attacker(enc, name, "player" if pvp else kind_of(e.get("PilotName")) or "npc", t)
            key = e.get("Target")
            if isinstance(key, str) and key:
                att["ship_key"] = key.lower()
                att["ship"] = _ship_name({"Ship": key, "Ship_Localised": e.get("Target_Localised")})
        if att is not None:
            att["killed"] = True
        enc["kills"] = enc.get("kills", 0) + 1
        if enc["outcome"] is not None:          # closed quietly before the reward came
            enc["outcome"] = "won"
        self._touch()

    def _on_docked(self, e: Dict[str, Any], t: float) -> None:
        self.docked = True
        self._close(t)

    def _on_undocked(self, e: Dict[str, Any], t: float) -> None:
        self.docked = False

    def _on_music(self, e: Dict[str, Any], t: float) -> None:
        """Combat music on or off: an open encounter waits FIGHT_QUIET_S for its next hit while it plays,
        QUIET_S from the moment it stops. Music alone opens no encounter (the commander may be the attacker)."""
        track = e.get("MusicTrack")
        fight = isinstance(track, str) and track.startswith("Combat_")
        if fight == self.fight:
            return
        self.fight = fight
        enc = self._open
        if enc is not None:
            enc["last"] = max(enc["last"], t)
            enc["fight"] = fight
            self._touch()

    def _on_load(self, e: Dict[str, Any], t: float) -> None:
        self._close(t)
        self.mode = mode_of(e.get("GameMode"))
        self._await = None
        self.fight = False
        self.hull, self.hull_t, self.hull_old = None, None, False
        self.shields_up = None
        self.docked = False

    def _on_end(self, e: Dict[str, Any], t: float) -> None:
        self._close(t)

    def _on_restart(self, e: Dict[str, Any], t: float) -> None:
        self._close(t)
        self._await = None

    def _on_repair(self, e: Dict[str, Any], t: float) -> None:
        if repairs_hull(e):
            self._set_hull(1.0, t)                  # RepairAll or a repair of the hull
        cost = e.get("Cost")
        enc = self._await
        if enc is None or isinstance(cost, bool) or not isinstance(cost, int) or cost <= 0:
            return
        enc["cost"] = cost
        if enc["outcome"] != "won":
            enc["outcome"] = "damaged"
        self._await = None
        self._touch()

    _ON: Dict[str, Any] = {
        "ReceiveText": _on_text, "Interdicted": _on_interdicted, "EscapeInterdiction": _on_escape,
        "UnderAttack": _on_under_attack, "ShieldState": _on_shield_state, "HullDamage": _on_hull,
        "ShipTargeted": _on_target, "FSDJump": _on_jump, "CarrierJump": _on_jump, "Location": _set_system,
        "Docked": _on_docked, "Undocked": _on_undocked, "Died": _on_died, "LoadGame": _on_load,
        "Shutdown": _on_restart,
        "Repair": _on_repair, "RepairAll": _on_repair, "Loadout": _on_loadout,
        "Bounty": _on_kill, "FactionKillBond": _on_kill, "PVPKill": _on_kill, "Music": _on_music,
        "RepairDrone": _on_limpets,
    }

    # ---- public
    def note_system(self, name: Any) -> bool:
        """19.12.2026: EDMC's current system while the journal has not told it yet (EDMC started mid-session:
        no FSDJump or Location since) - the log said "in None". Fills an open encounter's system too."""
        if self.system is not None or not isinstance(name, str) or not name:
            return False
        self.system = name
        if self._open is not None and self._open.get("system") is None:
            self._open["system"] = name
        self._touch()
        return True

    def feed(self, ev: str, e: Dict[str, Any], t: float) -> bool:
        """Take one journal event; True when the open encounter or the history changed."""
        handler = self._ON.get(ev)
        if handler is None or not isinstance(e, dict):
            return False
        rev = self._rev
        self._quiet(t)
        handler(self, e, t)
        return self._rev != rev

    def status(self, flags: Any) -> bool:
        """Status.json Flags bit 3 (shields up); only in the ship or a fighter, not docked, landed or in the SRV."""
        if isinstance(flags, bool) or not isinstance(flags, int):
            return False
        if not flags & _STATUS_SHIP or flags & (_STATUS_DOCKED | _STATUS_LANDED | _STATUS_SRV):
            return False
        rev = self._rev
        self._set_shields(bool(flags & _STATUS_SHIELDS))
        return self._rev != rev

    def tick(self, now: float) -> bool:
        """Close a quiet encounter."""
        rev = self._rev
        self._quiet(now)
        return self._rev != rev

    def snapshot(self) -> Dict[str, Any]:
        """A JSON-safe deep copy of the state."""
        return {"open": _copy_enc(self._open) if self._open else None,
                "closed": [_copy_enc(c) for c in list(self._closed)], "system": self.system,
                "security": self.security, "shields_up": self.shields_up, "hull": self.hull,
                "hull_t": self.hull_t, "hull_old": self.hull_old, "mode": self.mode}


# ---------------------------------------------------------------- the lines

MSG: Dict[str, str] = {
    "title_warn": "THREAT",
    "title_attack": "UNDER ATTACK",
    "pre_scan": 'Pirate "{name}" ({kind}) scanning cargo',
    "pre_hunt": 'Pirate "{name}" ({kind}) is hunting you',
    "pre_interdict": 'Pirate "{name}" ({kind}) starts an interdiction',
    "pre_declare": 'Pirate "{name}" ({kind}) declares an attack',
    "pre_demand": 'Pirate "{name}" ({kind}) demands cargo',
    "pre_bounty": 'Bounty hunter "{name}" ({kind}) is hostile',
    "more": "+{more} more",
    "kind_npc": "NPC",
    "kind_player": "PLAYER",
    "who": "{kind}: {name}",
    "who_unknown": "Attacker unknown",
    "ship_rank": "{ship} \u00b7 {rank}",
    "ship_only": "{ship} \u00b7 rank unknown",
    "lock_hint": "Lock target for details",
    "own_up": "Shields up \u00b7 Hull {hull} %",
    "own_down": "Shields DOWN \u00b7 Hull {hull} %",
    "own_shields_up": "Shields up",
    "own_shields_down": "Shields DOWN",
    "own_hull": "Hull {hull} %",
    "own_up_old": "Shields up \u00b7 Hull last {hull} %",
    "own_down_old": "Shields DOWN \u00b7 Hull last {hull} %",
    "own_hull_old": "Hull last {hull} %",
    "pre_anon": "Threat: sender unknown",
    "help_police": "Police on the way",
    "help_high": "Security high \u2013 police likely",
    "help_medium": "Security medium \u2013 police may come",
    "help_low": "Security low \u2013 police unlikely",
    "help_alone": "Criminal / anarchy \u2013 you are alone",
    "help_unknown": "Security unknown",
    "mode_solo": "Solo \u2013 no other players",
    "mode_group": "Private group \u2013 only its players",
    "danger_low": "Danger low \u2013 without guarantee",
    "danger_medium": "Danger medium \u2013 without guarantee",
    "danger_high": "Danger high \u2013 without guarantee",
    "why_player": "player",
    "why_rank": "rank {rank}",
    "why_size_s": "small ship",
    "why_size_m": "medium ship",
    "why_size_l": "large ship",
    "why_shields": "shields down",
    "why_hull": "hull {hullpct} %",
    "why_many": "{n} attackers",
    "why_rank_unknown": "rank unknown",
    "why_ship_unknown": "ship unknown",
    "out_escaped": "Attack by {who} ({kind}): escaped",
    "out_damaged": "Attack by {who} ({kind}): damage",
    "out_repaired": "Attack by {who} ({kind}): damage \u00b7 repair {cr} cr",
    "out_destroyed": "Attack by {who} ({kind}): ship destroyed",
    "out_won": "Attack by {who} ({kind}): attacker destroyed",
    "out_won_repaired": "Attack by {who} ({kind}): attacker destroyed \u00b7 repair {cr} cr",
}
_SEP = " \u00b7 "
_WARN_SIGN = "\u26a0 "


def msg(key: str, **a: Any) -> Dict[str, Any]:
    """A text as template + arguments (the shape of systasks.msg)."""
    return {"t": MSG[key], "a": a}


def render(m: Optional[Dict[str, Any]]) -> str:
    """A msg() in English."""
    if not m:
        return ""
    out = m["t"]
    for k, v in (m.get("a") or {}).items():
        out = out.replace("{%s}" % k, str(v))
    return out


def _join(msgs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Several msg()s as one item, joined by " · " (their argument names are unique)."""
    args: Dict[str, Any] = {}
    for m in msgs:
        args.update(m["a"])
    return {"t": _SEP.join(m["t"] for m in msgs), "a": args}


def _kind_word(kind: Any) -> str:
    return MSG["kind_player"] if kind == "player" else MSG["kind_npc"]


def _rank_word(rank: Any) -> Optional[str]:
    idx = rank_index(rank)
    return RANKS[idx] if idx is not None else None


def _help(help_key: str, mode: Any) -> Dict[str, Any]:
    """The help line; J1 (5.6.0): in Solo or a private group the game mode follows it - in Solo no
    player can be the attacker, in a group only its members. Open adds nothing (players possible)."""
    m = msg("help_" + help_key)
    return _join([m, msg("mode_" + mode)]) if mode in ("solo", "group") else m


def _level2_items(enc: Dict[str, Any], atts: List[Dict[str, Any]], help_key: str,
                  mode: Any = None) -> List[Dict[str, Any]]:
    up = [a for a in atts if not a["down"]] or atts
    if up:
        head = msg(enc.get("pre") or "pre_scan", name=up[0]["name"], kind=_kind_word(up[0].get("kind")))
    else:
        head = msg("pre_anon")
    if len(up) > 1:
        head = _join([head, msg("more", more=len(up) - 1)])
    return [head, _help(help_key, mode)]


def _ship_item(att: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    ship = att.get("ship") if att else None
    if not ship:
        return msg("lock_hint")
    rank = _rank_word(att.get("rank"))
    return msg("ship_rank", ship=ship, rank=rank) if rank else msg("ship_only", ship=ship)


_OWN_KEYS = ("own_up", "own_down", "own_shields_up", "own_shields_down", "own_hull",
             "own_up_old", "own_down_old", "own_hull_old")


def _own_item(shields_up: Any, hull: Any, old: bool = False) -> Optional[Dict[str, Any]]:
    """The commander's own state: shields and hull, whatever of the two is known; None when neither is.
    old: the hull is only the last known value ("Hull last 99 %")."""
    pct = None
    if isinstance(hull, (int, float)) and not isinstance(hull, bool):
        pct = int(round(hull * 100))
    end = "_old" if old else ""
    if isinstance(shields_up, bool):
        if pct is None:
            return msg("own_shields_up" if shields_up else "own_shields_down")
        return msg(("own_up" if shields_up else "own_down") + end, hull=pct)
    return msg("own_hull" + end, hull=pct) if pct is not None else None


def _level3_items(atts: List[Dict[str, Any]], snap: Dict[str, Any], help_key: str,
                  d: Dict[str, Any]) -> List[Dict[str, Any]]:
    # B5 (5.6.0): the attacker the danger is about (as danger() picks it), the latest of equals -
    # not simply the latest, which named an NPC above the reasons of an earlier player interdictor
    first = max(atts, key=lambda a: _attacker_points(a)[0]) if atts else None
    who = msg("who", kind=_kind_word(first.get("kind")), name=first["name"]) if first else msg("who_unknown")
    who["big"] = True
    items = [who, _ship_item(first)]
    own = _own_item(snap.get("shields_up"), snap.get("hull"), bool(snap.get("hull_old")))
    if own:
        items.append(own)
    items.append(_help(help_key, snap.get("mode")))
    items.append(msg("danger_" + d["level"]))
    items.append(_join([msg(k, **a) for k, a in zip(d["why"], d["args"])]))
    return items


def view(snap: Optional[Dict[str, Any]], now: float) -> Optional[Dict[str, Any]]:
    """The open warning of a Watch snapshot, or None when nothing is open or it is quiet (quiet_s).

    now is journal time (the last event's time plus the time since it was read), not the raw wall clock:
    the snapshot's times are journal timestamps.
    """
    enc = snap.get("open") if isinstance(snap, dict) else None
    if not isinstance(enc, dict) or now - enc["last"] >= quiet_s(enc):
        return None
    atts = sorted((a for a in enc["attackers"].values() if not a.get("killed")), key=lambda a: a["t"], reverse=True)
    help_key = "police" if enc["police"] else enc["security"]
    level = 3 if enc["level"] >= 3 else 2
    hull = None if snap.get("hull_old") else snap.get("hull")          # an old hull is no reason either way
    d = danger(atts, snap.get("shields_up"), hull) if level == 3 else None
    items = _level3_items(atts, snap, help_key, d) if d else _level2_items(enc, atts, help_key, snap.get("mode"))
    return {"level": level, "nn": "danger" if level == 3 else "warn", "until": enc["last"] + quiet_s(enc),
            "start": enc["start"], "attackers": atts, "help": help_key, "danger": d,
            "title": msg("title_attack" if level == 3 else "title_warn"), "items": items}


def nn_facts(v: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """facts["alerts"]["threat"] for systasks."""
    if not v:
        return None
    return {"level": v["nn"], "title": v["title"], "items": v["items"], "at": v["start"]}


def _fit(build: Any, name: str) -> str:
    """build(name) as a line of at most LINE_MAX characters; only the name is cut (with an ellipsis)."""
    line = build(name)
    over = len(line) - LINE_MAX
    if over > 0 and name:
        line = build(name[:max(1, len(name) - over - 1)] + "\u2026")
    return line


def _wrap(parts: List[str], width: int) -> List[str]:
    """Pack parts into lines of at most width characters, broken between parts."""
    lines: List[str] = []
    for p in parts:
        if lines and len(lines[-1]) + len(_SEP) + len(p) <= width:
            lines[-1] += _SEP + p
        else:
            lines.append(p)
    return lines


def _overlay_level2(v: Dict[str, Any]) -> List[Tuple[str, str]]:
    head = v["items"][0]
    name = str(head["a"].get("name", ""))

    def build(n: str) -> str:
        return _WARN_SIGN + render(dict(head, a=dict(head["a"], name=n)))
    return [(_fit(build, name), "warn"), (render(v["items"][1]), "data")]


def _overlay_level3(v: Dict[str, Any]) -> List[Tuple[str, str]]:
    who = v["items"][0]
    name = str(who["a"].get("name", ""))
    title = _WARN_SIGN + render(v["title"]) + _SEP

    def build(n: str) -> str:
        if not name:
            return title + render(who)
        return title + str(who["a"]["kind"]) + " " + n
    out = [(_fit(build, name), "alert"), (render(v["items"][1]), "data")]
    rest = v["items"][2:]
    if rest and rest[0]["t"] in [MSG[k] for k in _OWN_KEYS]:
        out.append((render(rest.pop(0)), "data"))
    help_col = "warn" if v["help"] in ("alone", "low") else "data"
    out.append((render(rest[0]), help_col))
    out.append((render(rest[1]), "warn"))
    why = [render(msg(k, **a)) for k, a in zip(v["danger"]["why"], v["danger"]["args"])]
    out.extend((t, "dim") for t in _wrap(why, LINE_MAX))
    return out


SCAN_SHOW_S = 20.0                                 # J2: how long a scan hint stays in the situation column


def stolen_aboard(e: Dict[str, Any]) -> Optional[int]:
    """J2 (5.6.0): tonnes of stolen cargo in the ship from a Cargo event that lists its Inventory
    (the game writes it on login and after cargo changes); None for an SRV or a Cargo without the list."""
    inv = e.get("Inventory")
    if e.get("Vessel", "Ship") != "Ship" or not isinstance(inv, list):
        return None
    return sum(int(i.get("Count") or 0) for i in inv if isinstance(i, dict) and i.get("Stolen"))


def scan_lines(e: Dict[str, Any], stolen: Optional[int]) -> List[Tuple[str, str]]:
    """J2 (5.6.0): the overlay lines for a Scanned event - someone scans us. A cargo scan with stolen
    goods aboard is a warning (security finds them: fine or bounty); otherwise a plain note."""
    kind = str(e.get("ScanType") or "Unknown")
    if kind == "Cargo" and stolen:
        return [(_WARN_SIGN + "CARGO SCAN \u2013 %d t stolen aboard" % stolen, "warn"),
                ("Police: fine or bounty likely", "data")]
    if kind == "Cargo":
        return [("Cargo scan" + (" \u2013 nothing stolen aboard" if stolen == 0 else ""), "data")]
    if kind == "Crime":
        return [("Crime scan \u2013 your bounties are seen", "data")]
    return [("You are being scanned (%s)" % kind.lower(), "data")]


def overlay_lines(v: Optional[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """English overlay lines (text, colour key alert|warn|data|dim), each at most LINE_MAX long."""
    if not v:
        return []
    return _overlay_level3(v) if v["level"] == 3 else _overlay_level2(v)
