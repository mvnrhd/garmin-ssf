from __future__ import annotations

import os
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


def open_saved_session(tokenstore: str | Path) -> GarminSession:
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


def fetch_activities(
    client: object,
    start: date,
    end: date,
) -> list[GarminActivity]:
    try:
        raw = client.get_activities_by_date(start.isoformat(), end.isoformat())
    except GARMIN_ERRORS as error:
        raise GarminToolError(_describe_error("Fetching activities", error)) from error
    except AttributeError as error:
        raise GarminToolError("Garmin client cannot fetch activities.") from error

    if isinstance(raw, dict):
        raw = raw.get("activities", [])

    activities = [parse_activity(item) for item in raw if isinstance(item, dict)]
    activities.sort(key=lambda item: item.start_local or datetime.min)
    return activities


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
) -> list[GarminLap]:
    try:
        raw = client.get_activity_laps(str(activity_id))
    except GARMIN_ERRORS as error:
        raise GarminToolError(_describe_error("Fetching laps", error)) from error
    except AttributeError as error:
        raise GarminToolError("Garmin client cannot fetch laps.") from error

    return parse_laps(raw)
