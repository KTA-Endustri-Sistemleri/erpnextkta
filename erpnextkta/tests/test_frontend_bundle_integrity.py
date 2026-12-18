import json
import os
from pathlib import Path

from erpnextkta.tests.test_utils import KTAUnitTestCase

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"
DIST_JS_DIR = PUBLIC_DIR / "dist" / "js"


class TestFrontendBundleIntegrity(KTAUnitTestCase):
    """Guardrail tests preventing duplicate Vue runtime bundling under public/."""

    def test_no_nested_package_json_or_node_modules_under_public(self):
        """Ensure no package.json or node_modules exists under erpnextkta/public (excluding dist)."""
        violations: list[str] = []

        for root, dirnames, filenames in os.walk(PUBLIC_DIR):
            if Path(root) == PUBLIC_DIR and "dist" in dirnames:
                dirnames.remove("dist")

            if "node_modules" in dirnames:
                violations.append(str(Path(root) / "node_modules"))
                dirnames.remove("node_modules")

            if "package.json" in filenames:
                violations.append(str(Path(root) / "package.json"))

        self.assertEqual(
            violations,
            [],
            f"Unexpected package.json or node_modules found under public/: {violations}",
        )

    def test_built_bundles_contain_single_vue_runtime(self):
        """Ensure each built bundle sourcemap references at most one Vue runtime."""
        map_files = sorted(DIST_JS_DIR.glob("*.bundle.*.js.map"))
        if not map_files:
            self.skipTest(f"No built bundle sourcemaps found under {DIST_JS_DIR}")

        for map_path in map_files:
            with self.subTest(bundle=map_path.name):
                data = json.loads(map_path.read_text(encoding="utf-8"))
                sources = data.get("sources") or []
                runtime_sources = [
                    src for src in sources if "runtime-core.esm-bundler.js" in src
                ]
                self.assertLessEqual(
                    len(runtime_sources),
                    1,
                    f"Bundle {map_path.name} contains multiple Vue runtimes: {runtime_sources}",
                )
