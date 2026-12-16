"""OsmiraCam and the Core agree on input profiles (audit C3).

The cases live in drivers/tests/data/input_profile_cases.json, read by this
test and by core/tests/test_input_profile_cases.py: what the Core accepts,
the instance must read. Change a bound or an action on one side: change the
other side and the cases too.
"""

import json
from pathlib import Path

import pytest

from osmiracam.control.mapping import Profile, ProfileError

CASES = json.loads(
    (Path(__file__).parents[3] / "drivers/tests/data/input_profile_cases.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_instance_reads_profiles_like_the_cases(case):
    data = {"id": "case", "label": "case", **case["profile"]}
    if case["expect"] == "invalid":
        with pytest.raises(ProfileError):
            Profile.from_dict(data)
    else:  # "valid", or "core_refuses" (older forms the instance still reads)
        Profile.from_dict(data)
