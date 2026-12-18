"""Check that `gradium` and `gradium-api` are released as one.

Both packages carry the same version, and `gradium` depends on exactly that
version of `gradium-api`: they are published together, and a `gradium` that
resolved to another `gradium-api` would be a combination nobody tested.

Usage:
    uv run python scripts/check_versions.py [EXPECTED_VERSION]
"""

import sys
from importlib import metadata


def main(argv: list[str]) -> int:
    gradium = metadata.version("gradium")
    api = metadata.version("gradium-api")
    pins = [
        requirement.replace(" ", "")
        for requirement in metadata.requires("gradium") or []
        if requirement.startswith("gradium-api")
    ]

    problems = []
    if gradium != api:
        problems.append(f"gradium is {gradium} but gradium-api is {api}")
    if pins != [f"gradium-api=={api}"]:
        problems.append(
            f"gradium must depend on gradium-api=={api}, it depends on {pins}"
        )
    if len(argv) > 1 and argv[1] != gradium:
        problems.append(f"expected version {argv[1]}, found {gradium}")

    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)  # noqa: T201
    if not problems:
        print(f"gradium and gradium-api are both at {gradium}")  # noqa: T201
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
