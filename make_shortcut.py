#!/usr/bin/env python3
"""Build one phone's shortcut, which collects that phone's pending steps into Health.

    python3 make_shortcut.py <phone>

Writes shortcuts/<phone>/Push Steps.shortcut. Send it to that phone and tap
Add Shortcut. The file contains that phone's secret address, so give it only
to the person it is for.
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


def build(base_url):
    fetch = action("downloadurl", WFURL=f"{base_url}/pending")
    number = action("detect.number", WFInput=output_of(fetch, "Contents of URL"))
    group = str(uuid.uuid4()).upper()
    if_pending = action(
        "conditional",
        GroupingIdentifier=group,
        WFControlFlowMode=0,  # If
        WFInput={"Type": "Variable", "Variable": output_of(number, "Numbers")},
        WFCondition=2,  # is greater than
        WFNumberValue="0",
    )
    log = action(
        "health.quantity.log",
        WFQuantitySampleType="Steps",
        # A quantity's Magnitude takes the bare pointer; wrapped, the phone shows "Unknown Variable".
        WFQuantitySampleQuantity=quantity(Magnitude=reference(number, "Numbers"), Unit="count"),
        WFQuantitySampleAdditionalQuantity=quantity(Unit="count"),
    )
    # Confirm comes after the log: if Health refuses the write, the shortcut
    # stops there and the steps stay pending on the server.
    confirm = action("downloadurl", WFURL=f"{base_url}/done", WFHTTPMethod="POST")
    end_if = action("conditional", GroupingIdentifier=group, WFControlFlowMode=2)
    return {
        "WFWorkflowActions": [fetch, number, if_pending, log, confirm, end_if],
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


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    name = sys.argv[1]
    try:
        shortcut = build(cloud.phone_url(name))
    except ValueError as error:
        sys.exit(str(error))
    # The phone shows the file's name as the shortcut's name, so the phone
    # name goes in the folder and every shortcut is just "Push Steps".
    out = cloud.HERE / "shortcuts" / name / "Push Steps.shortcut"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        unsigned = Path(tmp) / "unsigned.shortcut"
        unsigned.write_bytes(plistlib.dumps(shortcut, fmt=plistlib.FMT_BINARY))
        # iOS only imports signed shortcut files; signing goes through Apple.
        subprocess.run(
            ["shortcuts", "sign", "--mode", "anyone", "--input", unsigned, "--output", out],
            check=True,
        )
    print(f"Wrote {out.relative_to(cloud.HERE)}. Send it to that phone and tap Add Shortcut.")


if __name__ == "__main__":
    main()
