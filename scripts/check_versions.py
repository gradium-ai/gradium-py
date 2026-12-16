"""Check that `gradium` and `gradium-raw` are released as one.

Both packages carry the same version, and `gradium` depends on exactly that
version of `gradium-raw`: they are published together, and a `gradium` that
resolved to another `gradium-raw` would be a combination nobody tested.

Usage:
    uv run python scripts/check_versions.py [EXPECTED_VERSION]
"""

import sys
from importlib import metadata


def main(argv: list[str]) -> int:
    gradium = metadata.version("gradium")
    raw = metadata.version("gradium-raw")
    pins = [
        requirement.replace(" ", "")
        for requirement in metadata.requires("gradium") or []
        if requirement.startswith("gradium-raw")
    ]

    problems = []
    if gradium != raw:
        problems.append(f"gradium is {gradium} but gradium-raw is {raw}")
    if pins != [f"gradium-raw=={raw}"]:
        problems.append(
            f"gradium must depend on gradium-raw=={raw}, it depends on {pins}"
        )
    if len(argv) > 1 and argv[1] != gradium:
        problems.append(f"expected version {argv[1]}, found {gradium}")

    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)  # noqa: T201
    if not problems:
        print(f"gradium and gradium-raw are both at {gradium}")  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
