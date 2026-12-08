import json
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import reader  # noqa: E402
import make_vectors  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class SharedVectors(unittest.TestCase):
    """tests/vectors.json is the one file the reader and the terminal page's
    JavaScript must both pass."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "vectors.json"), encoding="utf-8") as f:
            cls.data = json.load(f)

    def test_the_file_is_for_the_rule_in_force(self):
        self.assertEqual(self.data["hash_rule"], reader.HASH_RULE)

    def test_the_file_is_what_the_reader_says_today(self):
        # a rule changed without the vectors being regenerated shows up here
        self.assertEqual(self.data, json.loads(json.dumps(make_vectors.build())))

    def test_hashes(self):
        for v in self.data["hash"]:
            self.assertEqual(reader.entry_hash(v["text"]), v["sha256"], v["case"])
        plain = next(v for v in self.data["hash"] if v["case"] == "plain")
        self.assertEqual(sum(v["sha256"] == plain["sha256"] for v in self.data["hash"]), 20)

    def test_entries(self):
        for v in self.data["validate"]:
            got = reader.validate(v["text"], v["kind"], v["terminated"])
            for part in ("conforming", "errors", "notes", "fragment", "key"):
                self.assertEqual(got[part], v[part], "%s: %s" % (v["case"], part))

    def test_composed_entries(self):
        import terminal
        for v in self.data["compose"]:
            inner = terminal.compose(v["fields"], v["struck"], v["transmitted"], v["seq"])
            self.assertEqual(inner, v["inner"], v["case"])
            self.assertEqual(terminal.wrap(inner), v["wrapped"], v["case"])

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_javascript_rules_pass_the_same_file(self):
        done = subprocess.run(["node", os.path.join(HERE, "test_rules.js")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
