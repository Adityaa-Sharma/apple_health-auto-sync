#!/usr/bin/env python3
"""Build a signed iPhone shortcut that logs steps into Health.

    python3 make_shortcut.py --ask      "Add Steps": asks how many steps, then logs them.
                                        Uses no server, so anyone can have it.
    python3 make_shortcut.py <phone>    "Push Steps": logs what was pushed to <phone>.
                                        Contains that phone's secret address, so give
                                        it only to the person it is for.

Files are written under shortcuts/. Send one to a phone and tap Add Shortcut.
"""
import plistlib
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import cloud


def action(kind, **parameters):
    return {
        "WFWorkflowActionIdentifier": f"is.workflow.actions.{kind}",
        "WFWorkflowActionParameters": {"UUID": str(uuid.uuid4()).upper(), **parameters},
    }


def reference(earlier, name):
    """A pointer to an earlier action's result."""
    return {
        "OutputName": name,
        "OutputUUID": earlier["WFWorkflowActionParameters"]["UUID"],
        "Type": "ActionOutput",
    }


def output_of(earlier, name):
    """That pointer as a whole parameter value, shown in Shortcuts as a variable pill."""
    return {"Value": reference(earlier, name), "WFSerializationType": "WFTextTokenAttachment"}


def quantity(**value):
    return {"Value": value, "WFSerializationType": "WFQuantityFieldValue"}


def log_steps_if_positive(source, name, between=()):
    """If <source's result> > 0: log it as steps, then run <between>. End If."""
    group = str(uuid.uuid4()).upper()
    return [
        action(
            "conditional",
            GroupingIdentifier=group,
            WFControlFlowMode=0,  # If
            WFInput={"Type": "Variable", "Variable": output_of(source, name)},
            WFCondition=2,  # is greater than
            WFNumberValue="0",
        ),
        action(
            "health.quantity.log",
            WFQuantitySampleType="Steps",
            # A quantity's Magnitude takes the bare pointer; wrapped, the phone shows "Unknown Variable".
            WFQuantitySampleQuantity=quantity(Magnitude=reference(source, name), Unit="count"),
            WFQuantitySampleAdditionalQuantity=quantity(Unit="count"),
        ),
        *between,
        action("conditional", GroupingIdentifier=group, WFControlFlowMode=2),  # End If
    ]


def shortcut(actions):
    return {
        "WFWorkflowActions": actions,
        "WFWorkflowClientVersion": "900",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": 59511, "WFWorkflowIconStartColor": 4274264319},
        "WFWorkflowImportQuestions": [],
        "WFWorkflowInputContentItemClasses": [],
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowHasShortcutInputVariables": False,
        "WFWorkflowTypes": [],
    }


def build(base_url):
    fetch = action("downloadurl", WFURL=f"{base_url}/pending")
    number = action("detect.number", WFInput=output_of(fetch, "Contents of URL"))
    # Confirm comes after the log: if Health refuses the write, the shortcut
    # stops there and the steps stay pending on the server.
    confirm = action("downloadurl", WFURL=f"{base_url}/done", WFHTTPMethod="POST")
    return shortcut([fetch, number, *log_steps_if_positive(number, "Numbers", [confirm])])


def build_ask():
    ask = action(
        "ask",
        WFAskActionPrompt="How many steps?",
        WFInputType="Number",
        WFAskActionAllowsDecimalNumbers=False,
        WFAskActionAllowsNegativeNumbers=False,
    )
    return shortcut([ask, *log_steps_if_positive(ask, "Provided Input")])


def write_signed(contents, out):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        unsigned = Path(tmp) / "unsigned.shortcut"
        unsigned.write_bytes(plistlib.dumps(contents, fmt=plistlib.FMT_BINARY))
        # iOS only imports signed shortcut files; signing goes through Apple.
        subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", unsigned, "--output", out],
            check=True,
        )
    print(f"Wrote {out.relative_to(cloud.HERE)}. Send it to a phone and tap Add Shortcut.")


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    # The phone shows the file's name as the shortcut's name.
    if sys.argv[1] == "--ask":
        return write_signed(build_ask(), cloud.HERE / "shortcuts" / "Add Steps.shortcut")
    name = sys.argv[1]
    try:
        contents = build(cloud.phone_url(name))
    except ValueError as error:
        sys.exit(str(error))
    # The phone name goes in the folder, so every phone's shortcut is just "Push Steps".
    write_signed(contents, cloud.HERE / "shortcuts" / name / "Push Steps.shortcut")


if __name__ == "__main__":
    main()
