"""Run: python3 -m unittest -v"""
import plistlib
import unittest

import make_shortcut

BASE = "http://mac.local:8787/secret"


def built():
    """The shortcut as the phone will read it: after a trip through the file format."""
    return plistlib.loads(plistlib.dumps(make_shortcut.build(BASE), fmt=plistlib.FMT_BINARY))


def kinds(actions):
    return [a["WFWorkflowActionIdentifier"].removeprefix("is.workflow.actions.") for a in actions]


def references(value):
    """Every action UUID that a parameter value points at."""
    if isinstance(value, dict):
        if value.get("Type") == "ActionOutput":
            yield value["OutputUUID"]
        for inner in value.values():
            yield from references(inner)


class ShortcutTest(unittest.TestCase):
    def setUp(self):
        self.actions = built()["WFWorkflowActions"]
        self.params = [a["WFWorkflowActionParameters"] for a in self.actions]

    def test_steps_are_logged_then_confirmed_and_only_inside_the_if(self):
        self.assertEqual(
            kinds(self.actions),
            ["downloadurl", "detect.number", "conditional", "health.quantity.log", "downloadurl", "conditional"],
        )
        self.assertEqual(self.params[2]["WFControlFlowMode"], 0)  # If
        self.assertEqual(self.params[5]["WFControlFlowMode"], 2)  # End If
        self.assertEqual(self.params[2]["GroupingIdentifier"], self.params[5]["GroupingIdentifier"])

    def test_the_if_runs_only_when_more_than_zero_steps_are_pending(self):
        self.assertEqual(self.params[2]["WFCondition"], 2)  # Shortcuts' code for "is greater than"
        self.assertEqual(self.params[2]["WFNumberValue"], "0")
        self.assertEqual(list(references(self.params[2])), [self.params[1]["UUID"]])

    def test_fetch_is_a_get_of_pending_and_confirm_is_a_post_to_done(self):
        self.assertEqual(self.params[0]["WFURL"], "http://mac.local:8787/secret/pending")
        self.assertNotIn("WFHTTPMethod", self.params[0])
        self.assertEqual(self.params[4]["WFURL"], "http://mac.local:8787/secret/done")
        self.assertEqual(self.params[4]["WFHTTPMethod"], "POST")

    def test_the_number_comes_from_the_fetch_and_is_what_gets_logged_as_steps(self):
        self.assertEqual(list(references(self.params[1])), [self.params[0]["UUID"]])
        log = self.params[3]
        self.assertEqual(log["WFQuantitySampleType"], "Steps")
        self.assertEqual(log["WFQuantitySampleQuantity"]["Value"]["Unit"], "count")
        # A quantity's Magnitude holds the reference bare. Wrapped like other
        # parameters, the phone shows "Unknown Variable" and logs nothing.
        self.assertEqual(
            log["WFQuantitySampleQuantity"]["Value"]["Magnitude"],
            {"OutputName": "Numbers", "OutputUUID": self.params[1]["UUID"], "Type": "ActionOutput"},
        )

    def test_ask_version_asks_for_a_number_and_logs_it_as_steps(self):
        actions = plistlib.loads(plistlib.dumps(make_shortcut.build_ask(), fmt=plistlib.FMT_BINARY))["WFWorkflowActions"]
        params = [a["WFWorkflowActionParameters"] for a in actions]
        self.assertEqual(kinds(actions), ["ask", "conditional", "health.quantity.log", "conditional"])
        self.assertEqual(params[0]["WFInputType"], "Number")
        self.assertEqual(params[1]["WFCondition"], 2)  # is greater than
        self.assertEqual(params[1]["WFNumberValue"], "0")
        self.assertEqual(list(references(params[1])), [params[0]["UUID"]])
        self.assertEqual(params[1]["GroupingIdentifier"], params[3]["GroupingIdentifier"])
        self.assertEqual(params[2]["WFQuantitySampleType"], "Steps")
        self.assertEqual(
            params[2]["WFQuantitySampleQuantity"]["Value"]["Magnitude"],
            {"OutputName": "Provided Input", "OutputUUID": params[0]["UUID"], "Type": "ActionOutput"},
        )

    def test_ask_version_contacts_no_server(self):
        self.assertNotIn("downloadurl", kinds(make_shortcut.build_ask()["WFWorkflowActions"]))

    def test_each_build_gets_its_own_action_ids(self):
        ids = [p["UUID"] for p in self.params]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertNotEqual(ids, [a["WFWorkflowActionParameters"]["UUID"] for a in built()["WFWorkflowActions"]])
