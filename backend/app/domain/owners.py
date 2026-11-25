"""Who owns a row of personal data: an anonymous device (guest) or a user account.

Both share one key column (`device_id`). A device id comes from the X-Device-Id header and cannot
contain a colon (api/deps.py), so no client can present the key of an account as its device id.
"""

_USER_PREFIX = "user:"


def user_owner(user_id: str) -> str:
    return f"{_USER_PREFIX}{user_id}"


def user_of(owner: str) -> str | None:
    """User id of an account's key; None for a guest device."""
    return owner.removeprefix(_USER_PREFIX) if owner.startswith(_USER_PREFIX) else None
