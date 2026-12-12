from __future__ import annotations

import re
from urllib.parse import unquote

# GET paths of the greening platform. Write methods are not listed.
GET_PATHS: tuple[str, ...] = (
    "/api/v1/auth/me/",
    "/api/v1/auth/schools/",
    "/api/v1/auth/schools/{id}/",
    "/api/v1/auth/schools/directory/",
    "/api/v1/auth/student-registration/class/{invite_uuid}/",
    "/api/v1/auth/teacher/classes/",
    "/api/v1/auth/teachers/",
    "/api/v1/auth/teachers/{id}/",
    "/api/v1/diary/care-types/",
    "/api/v1/diary/care-types/{id}/",
    "/api/v1/diary/entries/",
    "/api/v1/diary/entries/{id}/",
    "/api/v1/diary/fertilizers/",
    "/api/v1/diary/fertilizers/{id}/",
    "/api/v1/diary/phenophases/",
    "/api/v1/diary/phenophases/{id}/",
    "/api/v1/diary/recommendations/",
    "/api/v1/diary/recommendations/{id}/",
    "/api/v1/plants/",
    "/api/v1/plants/{id}/",
    "/api/v1/plants/{id}/history/",
    "/api/v1/plants/{id}/photos/",
    "/api/v1/plants/map/",
    "/api/v1/plants/phenophases/",
    "/api/v1/plants/phenophases/{id}/",
    "/api/v1/plants/photos/{id}/content/",
    "/api/v1/plants/requests/",
    "/api/v1/plants/requests/{id}/",
    "/api/v1/plants/species/",
    "/api/v1/plants/species/{id}/",
    "/api/v1/plants/statuses/",
    "/api/v1/plants/statuses/{id}/",
    "/api/v1/watering/logs/",
    "/api/v1/watering/logs/{id}/",
    "/api/v1/watering/schedules/",
    "/api/v1/watering/schedules/{id}/",
    "/api/v1/watering/weather/",
)

_SEGMENT = r"[A-Za-z0-9._-]+"


def _compile(template: str) -> re.Pattern[str]:
    parts: list[str] = []
    for piece in re.split(r"(\{[^}]+\})", template):
        if piece.startswith("{") and piece.endswith("}"):
            parts.append(_SEGMENT)
        else:
            parts.append(re.escape(piece))
    return re.compile("^" + "".join(parts) + "$")


_PATTERNS = tuple(_compile(path) for path in GET_PATHS)


def allowed_get_path(path: str) -> str | None:
    """Return a normalized GET path, or None if it is not an allowed platform read."""
    raw = unquote(path.strip())
    if not raw.startswith("/") or "://" in raw or ".." in raw or "\\" in raw:
        return None
    if "?" in raw or "#" in raw:
        return None
    if any(pattern.fullmatch(raw) for pattern in _PATTERNS):
        return raw
    return None


def photo_is_showable(photo: dict[str, object]) -> bool:
    if photo.get("archived_at"):
        return False
    if photo.get("has_children") is True and photo.get("consent") is not True:
        return False
    return True


def photo_paths(plant: dict[str, object]) -> list[list[str]]:
    photos = plant.get("photos")
    if not isinstance(photos, list):
        return []
    chosen: list[list[str]] = []
    for item in photos:
        if not isinstance(item, dict) or not photo_is_showable(item):
            continue
        paths: list[str] = []
        for key in ("thumbnail", "file"):
            value = item.get(key)
            if isinstance(value, str) and value.startswith("/") and value not in paths:
                paths.append(value)
        if not paths:
            continue
        chosen.append(paths)
    return chosen
