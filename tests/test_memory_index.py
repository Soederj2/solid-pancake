"""Tests for agent/scripts/memory_index.py, run against a throwaway memory directory."""

import importlib.util
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "agent" / "scripts" / "memory_index.py"

spec = importlib.util.spec_from_file_location("memory_index", SCRIPT)
memory_index = importlib.util.module_from_spec(spec)
spec.loader.exec_module(memory_index)


def entry(name: str, tags: str, body: str = "Body.") -> str:
    return f"---\nname: {name}\ndescription: About {name}.\ntype: project\ntags: [{tags}]\n---\n\n{body}\n"


class MemoryIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        # Mirror the real layout: <root>/agent/memory/{ltm,episodic,stm}
        mem = root / "agent" / "memory"
        for sub in ("ltm", "episodic", "stm"):
            (mem / sub).mkdir(parents=True)
        shutil.copy(REPO / "agent/memory/stm/_template.md", mem / "stm" / "_template.md")
        (mem / "ltm" / "_template.md").write_text(entry("template", "ignored"))
        (mem / "ltm" / "alpha.md").write_text(entry("alpha", "x, y", "Alpha body."))
        (mem / "ltm" / "beta.md").write_text(entry("beta", "y"))
        (mem / "episodic" / "2026-01-01-gamma.md").write_text(entry("gamma", "x"))

        self.saved = {k: getattr(memory_index, k) for k in ("MEMORY_DIR", "INDEX_FILE", "LTM_INDEX_FILE", "STM_FILE", "STM_TEMPLATE")}
        memory_index.MEMORY_DIR = mem
        memory_index.INDEX_FILE = mem / "TAGS.md"
        memory_index.LTM_INDEX_FILE = mem / "ltm" / "INDEX.md"
        memory_index.STM_FILE = mem / "stm" / "current.md"
        memory_index.STM_TEMPLATE = mem / "stm" / "_template.md"
        self.mem = mem

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(memory_index, k, v)
        self.tmp.cleanup()

    def run_quietly(self, fn, *args):
        with redirect_stdout(io.StringIO()):
            return fn(*args)

    def test_build_writes_both_indexes_and_skips_templates(self):
        self.run_quietly(memory_index.build)
        tags = (self.mem / "TAGS.md").read_text()
        self.assertIn("x: ltm/alpha.md, episodic/2026-01-01-gamma.md", tags)
        self.assertNotIn("ignored", tags)
        index = (self.mem / "ltm" / "INDEX.md").read_text()
        self.assertIn("- [alpha](alpha.md) — About alpha. #x #y", index)
        self.assertNotIn("template", index.split("\n", 3)[-1])

    def test_search_auto_builds_and_ranks_by_matching_tags(self):
        results = self.run_quietly(memory_index.search, ["x", "y"])
        self.assertEqual(results[0], ("ltm/alpha.md", 2))
        self.assertEqual({p for p, _ in results}, {"ltm/alpha.md", "ltm/beta.md", "episodic/2026-01-01-gamma.md"})

    def test_recall_is_idempotent(self):
        self.run_quietly(memory_index.recall, ["x", "y"], 1)
        self.run_quietly(memory_index.recall, ["x", "y"], 1)
        stm = (self.mem / "stm" / "current.md").read_text()
        self.assertEqual(stm.count("## Recalled from LTM"), 1)
        self.assertIn("Alpha body.", stm)


class TrackedExamples(unittest.TestCase):
    def test_example_memories_are_tagged_for_the_demo_skill(self):
        for path in (REPO / "agent/memory").glob("*/example-*.md"):
            with self.subTest(path.name):
                self.assertIn("taskdag", memory_index.read_tags(path))


if __name__ == "__main__":
    unittest.main()
