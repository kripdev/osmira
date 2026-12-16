"""The Core and OsmiraCam agree on input profiles (audit C3).

The cases live in drivers/tests/data/input_profile_cases.json, read by this
test and by modules/osmiracam/tests/test_profile_cases.py: what the Core
accepts, the instance must read. Change a bound or an action on one side:
change the other side and the cases too.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from osmiracore.schemas import ProfileData

CASES = json.loads(
    (Path(__file__).parents[2] / "drivers/tests/data/input_profile_cases.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_the_core_checks_profiles_like_the_cases(case):
    if case["expect"] == "valid":
        ProfileData.model_validate(case["profile"])
    else:  # "invalid", or "core_refuses" (older forms only the instance reads)
        with pytest.raises(ValidationError):
            ProfileData.model_validate(case["profile"])
