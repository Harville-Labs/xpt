from copy import deepcopy

DEFAULTS: dict[str, dict[str, str]] = {
    "hours": {"open": "09:00", "close": "17:00"},
    "buffer": {},
}


class UnknownSetting(Exception):
    def __init__(self, name: str):
        super().__init__(f"There is no setting {name!r}. Groups: {', '.join(DEFAULTS)}.")


def with_changes(changes: list[tuple[str, str]]) -> dict[str, dict[str, str]]:
    settings = deepcopy(DEFAULTS)
    for name, value in changes:
        group, _, key = name.partition(".")
        if group not in settings or not key:
            raise UnknownSetting(name)
        settings[group][key] = value
    return settings
