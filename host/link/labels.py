"""The four labels (design 4.7, 4.8, open question 4). The word "measured" appears in none of them."""

SIL = "SIL: same C source on PC, shed simulated"
HIL = "HIL: controller on RA6E2, shed simulated"
REAL = "REAL SENSOR: HS4001 on RA6E2, no shed attached"
EMU_REAL = "EMULATOR: no sensor, value from the command line"

_TABLE = {("emu-", "S"): SIL, ("ra6e2-", "S"): HIL, ("ra6e2-", "R"): REAL, ("emu-", "R"): EMU_REAL}


def label_for(fw: str, src: str) -> str:
    """Chosen only from the fw prefix of stat and the source letter; anything else is an error."""
    for (prefix, s), label in _TABLE.items():
        if isinstance(fw, str) and fw.startswith(prefix) and len(fw) > len(prefix) and src == s:
            return label
    raise ValueError(f"no label for firmware {fw!r} with source {src!r}")
