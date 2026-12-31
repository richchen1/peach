"""空闲内存预算：惰性路由、按需导出与空闲缓存回收的回归测试。"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from support.ledger import fresh_ledger  # noqa: E402

SRC_ROOT = Path(__file__).resolve().parents[1] / "src"


def _subprocess_imports(statement: str) -> list[str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{SRC_ROOT}{os.pathsep}{existing}" if existing else str(SRC_ROOT)
    code = f"import json, sys; {statement}; print(json.dumps(sorted(sys.modules)))"
    out = subprocess.check_output([sys.executable, "-c", code], env=env, text=True, encoding="utf-8")
    import json
    return json.loads(out)


class LazyImportBudgetTests(unittest.TestCase):
    def test_importing_peach_api_skips_heavy_and_unused_domain_modules(self):
        loaded = set(_subprocess_imports("import peach.api"))
        forbidden = (
            "peach.web_anime",
            "peach.web_movie",
            "peach.web_demosaic",
            "peach.web_organize",
            "peach.taste_history",
            "numpy",
            "cv2",
        )
        present = [name for name in forbidden if name in loaded]
        self.assertEqual(present, [], f"import peach.api unexpectedly loaded: {present}")

    def test_importing_web_contract_does_not_eagerly_load_domain_modules(self):
        loaded = set(_subprocess_imports("import peach.web_contract"))
        forbidden = (
            "peach.web_catalog",
            "peach.web_entity",
            "peach.web_batch",
            "peach.web_stats",
            "peach.web_review",
            "peach.web_router",
        )
        present = [name for name in forbidden if name in loaded]
        self.assertEqual(present, [], f"import peach.web_contract eagerly loaded: {present}")

    def test_web_contract_exports_match_all_and_resolve(self):
        from peach import web_contract

        self.assertEqual(set(web_contract._EXPORTS), set(web_contract.__all__))
        for name in web_contract.__all__:
            with self.subTest(name=name):
                self.assertIsNotNone(getattr(web_contract, name))
        self.assertTrue(set(web_contract.__all__).issubset(dir(web_contract)))
        with self.assertRaises(AttributeError):
            getattr(web_contract, "system_volume")


class IdleCacheEvictionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.db_path = fresh_ledger(self.root)

    def test_evict_idle_caches_clears_state_and_subsequent_queries_succeed(self):
        from peach.web_router import dispatch_api_get
        from peach.web_state import WebContract

        contract = WebContract(self.db_path)
        self.addCleanup(contract.stop_background_jobs)

        # 先跑一次查询填满聚合缓存、UDF 缓存与目录索引缓存。
        items_before = dispatch_api_get(contract, "/api/items", {"limit": "10"})
        facets_before = dispatch_api_get(contract, "/api/facets", {})
        contract.cached("idle-test-key", lambda: {"ok": True})
        contract.cached_lru("idle-lru-key", lambda: [1, 2, 3])
        contract._cover_entries["demo-001"] = ((0, 0), None)
        contract.published_versions = (1.0, {"asset": 1}, 1)
        contract.revision_cache_keys.add("idle-rev-key")
        with contract.read_connection() as connection:
            connection.execute("SELECT is_jav_code('SSIS-001'), normalise_code_key('ssis 001'), "
                               "infer_region('SSIS-001', ''), peach_normalize('Demo')")

        summary = contract.evict_idle_caches(trim_os_memory=False)
        self.assertGreaterEqual(summary["cache"], 1)
        self.assertGreaterEqual(summary["keyed_cache"], 1)
        self.assertEqual(summary["cover_entries"], 1)
        self.assertGreaterEqual(summary["udf_entries"], 4)
        self.assertFalse(summary["os_trimmed"])

        self.assertEqual(len(contract.cache), 0)
        self.assertEqual(len(contract.keyed_cache), 0)
        self.assertEqual(len(contract._cover_entries), 0)
        self.assertEqual(len(contract.cache_started), 0)
        self.assertIsNone(contract.published_versions)
        self.assertEqual(len(contract.revision_cache_keys), 0)
        self.assertEqual(len(contract.aggregate_locks), 0)
        for _name, _arity, fn in contract.database._sql_rules:
            self.assertEqual(fn.cache_info().currsize, 0)

        # 回收后再次查询必须正常工作且口径一致。
        self.assertEqual(dispatch_api_get(contract, "/api/items", {"limit": "10"}), items_before)
        self.assertEqual(dispatch_api_get(contract, "/api/facets", {}), facets_before)

    def test_evict_idle_caches_does_not_force_import_unloaded_modules(self):
        loaded = set(_subprocess_imports(
            "import tempfile; from pathlib import Path; from peach.web_state import WebContract; "
            "d = tempfile.TemporaryDirectory(); c = WebContract(Path(d.name)/'ledger.db'); "
            "c.evict_idle_caches(trim_os_memory=False); c.stop_background_jobs(); d.cleanup()"
        ))
        self.assertNotIn("peach.web_catalog", loaded)

    def test_evict_idle_caches_handles_os_trim_flag_safely(self):
        from peach.web_state import WebContract

        contract = WebContract(self.db_path)
        self.addCleanup(contract.stop_background_jobs)
        with patch("peach.web_state._trim_os_memory", return_value=True) as trim:
            summary = contract.evict_idle_caches(trim_os_memory=True)
        trim.assert_called_once()
        self.assertTrue(summary["os_trimmed"])


if __name__ == "__main__":
    unittest.main()
