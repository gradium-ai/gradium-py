#!/usr/bin/env bash
# Install the built wheels in a clean environment and use them the two ways
# people do: as the `gradium` command, and as a dependency of their own code.
#
# Usage: scripts/smoke_test_packages.sh DIST_DIR
set -euo pipefail

dist="$(cd "${1:?usage: $0 DIST_DIR}" && pwd)"
workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT
cd "$workdir"

uv venv --quiet env
uv pip install --quiet --python env/bin/python "$dist"/*.whl

echo "--- as a command"
env/bin/gradium --help > /dev/null
env/bin/gradium tts --help > /dev/null
env/bin/python -m gradium stt --help > /dev/null
# Without a key the command must fail with a message, not a traceback.
if output="$(env -u GRADIUM_API_KEY env/bin/gradium tts hello 2>&1)"; then
    echo "gradium tts succeeded without an API key" >&2
    exit 1
fi
case "$output" in
    "gradium: error: missing API key"*) ;;
    *) echo "unexpected output: $output" >&2; exit 1 ;;
esac

echo "--- as a dependency"
env/bin/python - <<'PY'
import gradium
import gradium_api
from gradium import GradiumClient, TTSSetup
from gradium.types import ApiKey, VoiceId
from gradium_api import GradiumApiClient, tts

assert gradium.__version__ == gradium_api.__version__
client = GradiumClient(api_key=ApiKey("gd_not_a_key"))
assert isinstance(client.api, GradiumApiClient)
assert TTSSetup is tts.SetupRequest
TTSSetup(voice_id=VoiceId("voice"))
print(f"gradium {gradium.__version__} and gradium-api import and construct")
PY

echo "--- run straight from the wheels, as uvx does"
uvx --quiet --from "$(ls "$dist"/gradium-*.whl)" \
    --with "$(ls "$dist"/gradium_api-*.whl)" gradium --help > /dev/null

echo "packages are usable as a command and as a dependency"
