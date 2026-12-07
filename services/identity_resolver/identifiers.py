"""Canonicalize explicitly recognized ID formats and preserve opaque legacy IDs."""
import re

from fastapi import HTTPException
from sqlalchemy import func, select
from database.models import UserIdentity

_FORMATTED = re.compile(r"(ET|FID)[ /-]*([0-9][0-9 /-]*)", re.IGNORECASE)


def canonical_id(value):
    value = value.strip()
    match = _FORMATTED.fullmatch(value)
    if not match:
        return value
    prefix = match[1].upper()
    digits = re.sub(r"[ /-]", "", match[2])
    if prefix == "ET" and 8 <= len(digits) <= 12:
        return "ET-" + digits[:4] + "-" + digits[4:]
    if prefix == "FID" and 6 <= len(digits) <= 12:
        return "FID-" + digits
    return value


def find_identity(db, supplied_id, *, lock=False):
    key = canonical_id(supplied_id)
    if _FORMATTED.fullmatch(key) and key.startswith(("ET-", "FID-")):
        column = func.upper(func.trim(UserIdentity.national_id))
        for separator in (" ", "/", "-"):
            column = func.replace(column, separator, "")
        predicate = column == key.replace("-", "")
    else:
        predicate = func.trim(UserIdentity.national_id) == key
    query = select(UserIdentity).where(predicate).limit(2)
    if lock:
        query = query.with_for_update()
    matches = db.scalars(query).all()
    if len(matches) > 1:
        raise HTTPException(409, "Conflicting ID formats in the registry. Administrator review required.")
    return matches[0] if matches else None
