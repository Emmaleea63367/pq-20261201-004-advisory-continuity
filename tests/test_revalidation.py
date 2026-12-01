import copy
import unittest

from screening.input import hash_text
from tests.world import World


class Revalidation(unittest.TestCase):
    def setUp(self):
        self.w = World(self)

    def _package_two_caption_paths(self):
        body = self.w.specimen(partner=True, clean=True)
        body["components"][1].update(self.w.case["fixed_component"])
        body["components"].append({
            "id": "caption-lite",
            "product": "caption-sandbox",
            "version": "2.0.0",
            "role": "caption-reader",
            "requirements": [],
            "features": [],
            "build": hash_text("合成字幕精简构建"),
        })
        body["components"][2]["requirements"] = ["caption-lite"]
        return body

    def _issue(self, id_value, scan):
        return self.w.run("publisher", "issue-release",
                          {"id": id_value, "scan": scan, "previous": None})

    def test_new_notice_stops_one_channel_and_other_continues(self):
        first_feed = self.w.feed["digest"]
        self.w.register(self._package_two_caption_paths())
        self.w.scan("public-scan")
        self.w.scan("partner-scan", channel="partner-review")
        public = self._issue("public-copy", "public-scan")
        partner = self._issue("partner-copy", "partner-scan")
        self.w.notice_update(self.w.case["later_notice"])

        stopped = self.w.run("publisher", "check-release", {"id": "public-copy"})
        self.assertEqual(stopped["digest"], public["digest"])
        self.assertFalse(stopped["active"])
        self.assertEqual(stopped["assessment"]["stale_reasons"], ["catalogue-updated"])
        basis = stopped["assessment"]["catalogue_basis"]
        self.assertEqual(basis["state"], "superseded")
        self.assertFalse(basis["usable"])
        self.assertEqual((basis["scan_sequence"], basis["current_sequence"]), (1, 2))
        self.assertEqual([row["change"] for row in basis["changes"]], ["added"])
        self.assertEqual(basis["changes"][0]["advisory"], "sandbox-caption-lifecycle")
        self.w.rejects("blocked", "publisher", "export-release", {"id": "public-copy"})

        continuing = self.w.run("publisher", "check-release", {"id": "partner-copy"})
        self.assertTrue(continuing["active"])
        basis = continuing["assessment"]["catalogue_basis"]
        self.assertEqual(basis["state"], "revalidated")
        self.assertTrue(basis["usable"])
        self.assertEqual(basis["changes"], [])
        envelope = self.w.run("publisher", "export-release", {"id": "partner-copy"})
        self.assertEqual(envelope["digest"], partner["digest"])

        effects = self.w.run("auditor", "catalogue-changes", {})
        self.assertEqual(effects["sequence"], 2)
        self.assertEqual(effects["notices"], [
            {"id": "sandbox-caption-lifecycle", "revision": 1, "change": "added", "fields": []}])
        states = {row["release"]: row["state"] for row in effects["releases"]}
        self.assertEqual(states, {"partner-copy": "revalidated", "public-copy": "superseded"})

        widened = copy.deepcopy(self.w.case["feed"]["notices"][0])
        widened["revision"] = 2
        widened["ranges"] = [{"start": "1.0.0", "end": "2.5.0"}]
        widened["features"] = []
        self.w.notice_update(widened)

        halted = self.w.run("publisher", "check-release", {"id": "partner-copy"})
        self.assertFalse(halted["active"])
        basis = halted["assessment"]["catalogue_basis"]
        self.assertEqual(basis["state"], "superseded")
        self.assertEqual((basis["scan_sequence"], basis["current_sequence"]), (1, 3))
        self.assertEqual([row["advisory"] for row in basis["changes"]], ["sandbox-caption-bounds"])
        self.w.rejects("blocked", "publisher", "export-release", {"id": "partner-copy"})

        effects = self.w.run("auditor", "catalogue-changes", {})
        self.assertEqual(effects["notices"], [
            {"id": "sandbox-caption-bounds", "revision": 2,
             "change": "substance", "fields": ["features", "ranges"]}])
        states = {row["release"]: row["state"] for row in effects["releases"]}
        self.assertEqual(states, {"partner-copy": "superseded", "public-copy": "superseded"})
        record = self.w.run("auditor", "release-basis",
                            {"id": "partner-copy", "digest": partner["digest"]})
        self.assertEqual(record["catalogue_digest"], first_feed)

    def test_catalogue_changes_respects_channel_scope(self):
        self.w.register(self._package_two_caption_paths())
        self.w.scan("public-scan")
        self.w.scan("partner-scan", channel="partner-review")
        self._issue("public-copy", "public-scan")
        self._issue("partner-copy", "partner-scan")
        self.w.notice_update(self.w.case["later_notice"])
        self.w.run("admin", "add-member", {
            "id": "regional", "organization": "region", "role": "analyst", "channel": "public-web",
        })
        scoped = self.w.run("regional", "catalogue-changes", {"channel": "public-web"})
        self.assertEqual([row["release"] for row in scoped["releases"]], ["public-copy"])
        self.assertEqual(scoped["releases"][0]["state"], "superseded")
        self.w.rejects("scope", "regional", "catalogue-changes", {"channel": "partner-review"})
        self.w.rejects("scope", "regional", "catalogue-changes", {})

    def test_exception_must_be_re_reviewed_when_its_advisory_changes(self):
        base = self.w.register()
        scan = self.w.scan("old")
        key = scan["findings"][0]["id"]
        entry = {
            "id": "delayed-upgrade",
            "scan": "old",
            "finding": key,
            "package_digest": base["digest"],
            "justification": "演练中改版尚未完成",
            "control": "仅放行本次限定副本",
            "expires": self.w.at + 600,
        }
        self.w.run("editor", "request-exception", entry)
        self.w.run("analyst", "review-finding", {
            "scan": "old",
            "finding": key,
            "decision": "reviewed-risk",
            "rationale": "确证受影响的构建仍在允许独立复核范围内",
        })
        self.w.run("admin", "approve-exception", {"id": entry["id"]})
        self._issue("temporary", "old")
        initial = self.w.run("publisher", "check-release", {"id": "temporary"})
        self.assertTrue(initial["active"])
        self.assertEqual(initial["assessment"]["catalogue_basis"]["state"], "current")

        reworded = copy.deepcopy(self.w.case["feed"]["notices"][0])
        reworded["revision"] = 2
        reworded["title"] = "虚构字幕组件的受控输入边界公告（措辞修订）"
        self.w.notice_update(reworded)
        state = self.w.run("publisher", "check-release", {"id": "temporary"})
        self.assertTrue(state["active"])
        basis = state["assessment"]["catalogue_basis"]
        self.assertEqual(basis["state"], "revalidated")
        self.assertEqual(basis["exceptions_recheck"], [])
        self.assertEqual(state["assessment"]["decisions"][0]["state"], "excepted")
        effects = self.w.run("auditor", "catalogue-changes", {})
        self.assertEqual(effects["notices"][0]["change"], "wording")
        self.assertEqual(effects["notices"][0]["fields"], [])

        widened = copy.deepcopy(reworded)
        widened["revision"] = 3
        widened["ranges"] = [{"start": "1.0.0", "end": "2.5.0"}]
        self.w.notice_update(widened)
        state = self.w.run("publisher", "check-release", {"id": "temporary"})
        self.assertFalse(state["active"])
        self.assertTrue(state["exception_changed"])
        basis = state["assessment"]["catalogue_basis"]
        self.assertEqual(basis["state"], "revalidated")
        self.assertEqual(basis["changes"], [])
        self.assertFalse(basis["usable"])
        self.assertEqual([row["exception"] for row in basis["exceptions_recheck"]], [entry["id"]])
        decision = state["assessment"]["decisions"][0]
        self.assertEqual(decision["state"], "awaits-re-review")
        self.assertIsNone(decision["exception"])
        self.w.rejects("blocked", "publisher", "export-release", {"id": "temporary"})

        renewed = self.w.scan("renewed")
        self.assertNotEqual(renewed["findings"][0]["id"], key)
        gate = self.w.run("publisher", "release-status", {"scan": "renewed"})
        self.assertEqual(gate["decisions"][0]["state"], "awaits-review")
        self.assertFalse(gate["eligible"])

    def test_backport_recognition_requires_the_exact_build(self):
        self.w.register()
        scan = self.w.scan("watched")
        self.assertEqual(len(scan["findings"]), 1)
        other = copy.deepcopy(self.w.case["feed"]["notices"][0])
        other["revision"] = 2
        other["backports"] = [{
            "version": "1.7.1",
            "build": hash_text("同一版本的其他构建"),
            "reference": "fix-review",
        }]
        self.w.notice_update(other)
        gate = self.w.run("publisher", "release-status", {"scan": "watched"})
        self.assertEqual(gate["catalogue_basis"]["state"], "revalidated")
        self.assertEqual(gate["blocking"], [scan["findings"][0]["id"]])
        self.assertFalse(gate["eligible"])

        exact = copy.deepcopy(other)
        exact["revision"] = 3
        exact["backports"] = other["backports"] + [{
            "version": "1.7.1",
            "build": self.w.case["package"]["components"][1]["build"],
            "reference": "fix-review-exact",
        }]
        self.w.notice_update(exact)
        gate = self.w.run("publisher", "release-status", {"scan": "watched"})
        self.assertEqual(gate["stale_reasons"], ["catalogue-updated"])
        basis = gate["catalogue_basis"]
        self.assertEqual(basis["state"], "superseded")
        self.assertEqual([row["change"] for row in basis["changes"]], ["withdrawn"])
        fresh = self.w.scan("fresh")
        self.assertEqual(fresh["findings"], [])
        self.assertEqual(fresh["excluded_components"][0]["result"], "confirmed-backport")
        self.assertTrue(self.w.run("publisher", "release-status", {"scan": "fresh"})["eligible"])

    def test_unrelated_notice_lets_old_scan_issue_without_full_rescan(self):
        self.w.register(self.w.specimen(partner=True, clean=True))
        self.w.scan("public-scan")
        self.w.scan("partner-scan", channel="partner-review")
        self.w.notice_update(self.w.case["later_notice"])

        gate = self.w.run("publisher", "release-status", {"scan": "partner-scan"})
        self.assertTrue(gate["eligible"])
        basis = gate["catalogue_basis"]
        self.assertEqual(basis["state"], "revalidated")
        self.assertEqual((basis["scan_sequence"], basis["current_sequence"]), (1, 2))
        issued = self._issue("partner-copy", "partner-scan")
        envelope = self.w.run("publisher", "export-release", {"id": "partner-copy"})
        self.assertEqual(envelope["digest"], issued["digest"])

        public_gate = self.w.run("publisher", "release-status", {"scan": "public-scan"})
        self.assertEqual(public_gate["catalogue_basis"]["state"], "revalidated")
        self.assertFalse(public_gate["eligible"])
        self.assertEqual(len(public_gate["blocking"]), 1)
