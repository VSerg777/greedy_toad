"""Check the launch paths without opening a browser or replacing catalogs."""
import base64
import io
import runpy
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from service_scripts import _run_parsers as run_parsers
from service_scripts.grocery_catalog import ADDITIONAL_CATALOGS, FILES, render_page


class ProjectPathsTest(unittest.TestCase):
    def test_dashboard_embeds_the_project_assets(self):
        root = Path(__file__).resolve().parents[1]
        html = render_page({})
        logo = base64.b64encode((root / "assets" / "greedy_toad_logo.png").read_bytes()).decode("ascii")
        editor = (root / "assets" / "basket-editor.js").read_text(encoding="utf-8")
        self.assertTrue("data:image/png;base64," + logo in html)
        self.assertTrue(editor in html)

    def test_both_modes_launch_the_current_scripts(self):
        for flag, command in [([], 'run'), (['--parallel'], 'Popen')]:
            with self.subTest(flag=flag), patch.object(sys, 'argv', [run_parsers.__file__, *flag]), \
                    patch.object(run_parsers.subprocess, command) as launch, redirect_stdout(io.StringIO()):
                launch.return_value.returncode = 0
                launch.return_value.wait.return_value = 0
                launch.return_value.poll.return_value = 0
                self.assertEqual(run_parsers.main(), 0)
                scripts = [Path(call.args[0][-1]) for call in launch.call_args_list]
                self.assertEqual(scripts, [run_parsers.PROJECT_ROOT / 'parsers' / name
                                           for name in run_parsers.PARSERS])
                for script in scripts:
                    self.assertTrue(script.is_file(), script)

    def test_parser_outputs_match_case_sensitive_dashboard_inputs(self):
        # Run imports from the parser directory without relying on the test runner’s path.
        outputs = []
        isolated = [s for s in sys.path if Path(s).resolve() != run_parsers.PROJECT_ROOT]
        with patch.object(sys, 'path', [str(run_parsers.PARSER_DIR), *isolated]):
            for filename in run_parsers.PARSERS:
                parser = runpy.run_path(str(run_parsers.PARSER_DIR / filename))
                output = parser['COMBINED_RESULTS']
                self.assertEqual(output.parent, run_parsers.PROJECT_ROOT / 'product_lists')
                outputs.append(output.name)
        self.assertCountEqual(outputs, [*FILES.values(), ADDITIONAL_CATALOGS['Lenta'][0]])
