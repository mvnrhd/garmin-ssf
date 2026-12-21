from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

from garminconnect import Garmin
from garminconnect.exceptions import (
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

from .models import GarminActivity, GarminLap, GarminSession

DEFAULT_TOKEN_DIR = ".garmin"
DEFAULT_CACHE_DIR = Path("output") / "garmin"
CACHE_NAME_RE = re.compile(r"^activities_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.json$")

GARMIN_ERRORS = (
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)


class GarminToolError(RuntimeError):
    """Friendly, user-facing Garmin error."""


def resolve_tokenstore(value: str | Path | None = None) -> Path:
    if value:
        return Path(value).expanduser()
    from_env = os.getenv("GARMINTOKENS")
    if from_env:
        return Path(from_env).expanduser()
    return Path(DEFAULT_TOKEN_DIR)


def token_file_path(tokenstore: str | Path) -> Path:
    path = Path(tokenstore).expanduser()
    if path.suffix.casefold() == ".json":
        return path
    return path / "garmin_tokens.json"


def has_tokens(tokenstore: str | Path) -> bool:
    return token_file_path(tokenstore).exists()


def _describe_error(action: str, error: Exception) -> str:
    if isinstance(error, GarminConnectTooManyRequestsError):
        detail = "Too many login/API requests. Please wait a few minutes."
    elif isinstance(error, GarminConnectAuthenticationError):
        detail = "Authentication failed. Run 'login' again and check email/password/MFA."
    elif isinstance(error, GarminConnectConnectionError):
        detail = f"Garmin Connect is not reachable: {error}"
    else:
        detail = str(error)
    return f"{action}: {detail}"


def _prompt_mfa() -> str:
    return input("MFA code: ").strip()


def login_session(
    email: str,
    password: str,
    tokenstore: str | Path,
    *,
    prompt_mfa: Callable[[], str] | None = None,
    force: bool = False,
) -> GarminSession:
    if force and has_tokens(tokenstore):
        try:
            Garmin().logout(str(tokenstore))
        except GARMIN_ERRORS as error:
            raise GarminToolError(_describe_error("Resetting old tokens", error)) from error

    client = Garmin(
        email=email,
        password=password,
        prompt_mfa=prompt_mfa or _prompt_mfa,
    )
    try:
        status, _state = client.login(str(tokenstore))
    except GARMIN_ERRORS as error:
        raise GarminToolError(_describe_error("Login", error)) from error

    if status == "needs_mfa":
        raise GarminToolError("MFA is still pending. Please retry the login.")

    try:
        timezone = client.get_user_timezone()
    except GARMIN_ERRORS:
        timezone = None

    return GarminSession(client=client, tokenstore=Path(tokenstore), timezone=timezone)


def open_cached_session(tokenstore: str | Path) -> GarminSession:
    client = Garmin()
    try:
        status, _state = client.login(str(tokenstore))
    except GARMIN_ERRORS as error:
        if not has_tokens(tokenstore):
            raise GarminToolError(
                "No saved Garmin tokens. Run 'python -m garmin_ssf login' first."
            ) from error
        raise GarminToolError(_describe_error("Using saved tokens", error)) from error

    if status == "needs_mfa":
        raise GarminToolError("MFA is still pending. Run 'login' again.")

    try:
        timezone = client.get_user_timezone()
    except GARMIN_ERRORS:
        timezone = None

    return GarminSession(client=client, tokenstore=Path(tokenstore), timezone=timezone)


def logout_tokenstore(tokenstore: str | Path) -> Path:
    path = token_file_path(tokenstore)
    try:
        Garmin().logout(str(tokenstore))
    except GARMIN_ERRORS as error:
        raise GarminToolError(_describe_error("Logout", error)) from error
    return path


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_start(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def parse_activity(raw: dict[str, Any]) -> GarminActivity:
    activity_type = raw.get("activityType")
    if isinstance(activity_type, dict):
        type_key = str(activity_type.get("typeKey") or "unknown")
    else:
        type_key = str(activity_type or "unknown")

    start = _parse_start(raw.get("startTimeLocal")) or _parse_start(
        raw.get("startTimeGMT")
    )
    distance_m = _number(raw.get("distance"))
    duration = (
        _number(raw.get("duration"))
        or _number(raw.get("elapsedDuration"))
        or _number(raw.get("movingDuration"))
    )
    avg_speed = _number(raw.get("averageSpeed"))

    pace = None
    if avg_speed and avg_speed > 0:
        pace = 1000 / avg_speed
    elif distance_m and distance_m > 0 and duration and duration > 0:
        pace = duration / (distance_m / 1000)

    return GarminActivity(
        activity_id=str(raw.get("activityId") or ""),
        name=str(raw.get("activityName") or "Activity"),
        activity_type=type_key,
        start_local=start,
        distance_km=round(distance_m / 1000, 2) if distance_m is not None else None,
        duration_seconds=duration,
        avg_hr=_number(raw.get("averageHR")),
        max_hr=_number(raw.get("maxHR")),
        avg_pace_sec_per_km=pace,
        elevation_gain=_number(raw.get("elevationGain")),
        raw=raw,
    )


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    total = int(round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_pace(seconds_per_km: float | None) -> str:
    if not seconds_per_km or seconds_per_km <= 0:
        return "-"
    total = int(round(seconds_per_km))
    minutes, secs = divmod(total, 60)
    return f"{minutes}:{secs:02d}/km"


def format_km(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.2f}".replace(".", ",")


def cache_path_for(start: date, end: date, cache_dir: str | Path) -> Path:
    directory = Path(cache_dir).expanduser()
    return directory / f"activities_{start.isoformat()}_{end.isoformat()}.json"


def fetch_activities(
    client: object,
    start: date,
    end: date,
    *,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    refresh: bool = False,
) -> tuple[list[GarminActivity], Path, str]:
    path = cache_path_for(start, end, cache_dir)
    source = "cache"

    if path.exists() and not refresh:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise GarminToolError(f"Could not read activity cache: {error}") from error
    else:
        try:
            raw = client.get_activities_by_date(start.isoformat(), end.isoformat())
        except GARMIN_ERRORS as error:
            raise GarminToolError(_describe_error("Fetching activities", error)) from error
        except AttributeError as error:
            raise GarminToolError("Garmin client cannot fetch activities.") from error

        if isinstance(raw, dict):
            raw = raw.get("activities", [])

        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_text(
                json.dumps(raw, ensure_ascii=False, indent=2, sort_keys=True, default=str),
                encoding="utf-8",
            )
        except OSError as error:
            raise GarminToolError(f"Could not write activity cache: {error}") from error
        source = "garmin"

    activities = [parse_activity(item) for item in raw if isinstance(item, dict)]
    activities.sort(key=lambda item: item.start_local or datetime.min)
    return activities, path, source


def find_cache_file(
    start: date,
    end: date,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
) -> Path | None:
    directory = Path(cache_dir).expanduser()
    exact = cache_path_for(start, end, directory)
    if exact.exists():
        return exact
    if not directory.exists():
        return None

    covering: list[tuple[int, Path]] = []
    for candidate in directory.glob("activities_*.json"):
        match = CACHE_NAME_RE.match(candidate.name)
        if not match:
            continue
        try:
            cached_start = date.fromisoformat(match.group(1))
            cached_end = date.fromisoformat(match.group(2))
        except ValueError:
            continue
        if cached_start <= start and cached_end >= end:
            covering.append(((cached_end - cached_start).days, candidate))

    if not covering:
        return None
    covering.sort(key=lambda item: item[0])
    return covering[0][1]


def load_cached_activities(
    start: date,
    end: date,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
) -> tuple[list[GarminActivity], Path]:
    path = find_cache_file(start, end, cache_dir)
    if path is None:
        expected = cache_path_for(start, end, cache_dir)
        raise GarminToolError(
            f"No activity cache at {expected}. Run 'activities --from ... --to ...' first."
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GarminToolError(f"Could not read activity cache: {error}") from error
    return [parse_activity(item) for item in raw if isinstance(item, dict)], path


def load_cached_laps(
    activity_id: str | int,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
) -> list[GarminLap]:
    path = laps_cache_path(activity_id, cache_dir)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return parse_laps(raw)


def laps_cache_path(activity_id: str | int, cache_dir: str | Path) -> Path:
    return Path(cache_dir).expanduser() / f"activity_{activity_id}_laps.json"


def parse_laps(raw: Any) -> list[GarminLap]:
    if isinstance(raw, dict):
        items = raw.get("lapDTOs") or raw.get("laps") or []
    elif isinstance(raw, list):
        items = raw
    else:
        items = []

    laps: list[GarminLap] = []
    for position, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        distance_m = _number(item.get("distance"))
        duration = (
            _number(item.get("duration"))
            or _number(item.get("elapsedDuration"))
            or _number(item.get("movingDuration"))
        )
        speed = _number(item.get("averageSpeed"))
        avg_power = _number(item.get("averagePower"))
        if avg_power is None:
            avg_power = _number(item.get("avgPower"))
        pace = None
        if speed and speed > 0:
            pace = 1000 / speed
        elif distance_m and distance_m > 0 and duration and duration > 0:
            pace = duration / (distance_m / 1000)

        try:
            index = int(item.get("lapIndex") or position)
        except (TypeError, ValueError):
            index = position

        laps.append(
            GarminLap(
                index=index,
                distance_m=distance_m,
                duration_seconds=duration,
                avg_hr=_number(item.get("averageHR")),
                max_hr=_number(item.get("maxHR")),
                avg_speed_mps=speed,
                avg_pace_sec_per_km=pace,
                avg_power_w=avg_power,
            )
        )
    return laps


def fetch_activity_laps(
    client: object,
    activity_id: str | int,
    *,
    cache_dir: str | Path = DEFAULT_CACHE_DIR,
    refresh: bool = False,
) -> tuple[list[GarminLap], Path, str]:
    path = laps_cache_path(activity_id, cache_dir)
    source = "cache"

    if path.exists() and not refresh:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise GarminToolError(f"Could not read lap cache: {error}") from error
    else:
        try:
            raw = client.get_activity_laps(str(activity_id))
        except GARMIN_ERRORS as error:
            raise GarminToolError(_describe_error("Fetching laps", error)) from error
        except AttributeError as error:
            raise GarminToolError("Garmin client cannot fetch laps.") from error

        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_text(
                json.dumps(raw, ensure_ascii=False, indent=2, sort_keys=True, default=str),
                encoding="utf-8",
            )
        except OSError as error:
            raise GarminToolError(f"Could not write lap cache: {error}") from error
        source = "garmin"

    return parse_laps(raw), path, source
