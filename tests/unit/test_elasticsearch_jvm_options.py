from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
FLAG = "-XX:-UseBASE64Intrinsics"


class TestElasticsearchJvmOptions(unittest.TestCase):
    def test_custom_options_follow_desired_state(self):
        main = yaml.safe_load((ROOT / "roles/elasticsearch/tasks/main.yml").read_text())
        for suffix in ("", " (pre-upgrade)"):
            with self.subTest(path=suffix or "normal"), tempfile.TemporaryDirectory() as name:
                directory = Path(name)
                options_dir = directory / "jvm.options.d"
                options_dir.mkdir()
                config = options_dir / "90-custom.options"
                heap = options_dir / "10-heap.options"
                heap.write_text("-Xms1g\n-Xmx1g\n")
                available = main if not suffix else next(
                    task["block"] for task in main
                    if any(t.get("name") == "Set jvm custom options" + suffix
                           for t in task.get("block", []))
                )
                tasks = [task.copy() for task in available if task.get("name") in (
                    "Set jvm custom options" + suffix,
                    "Remove empty jvm custom options" + suffix,
                )]
                for task in tasks:
                    if "ansible.builtin.template" in task:
                        module = task["ansible.builtin.template"].copy()
                        module["src"] = str(ROOT / "roles/elasticsearch/templates" / module["src"])
                        module.pop("owner")
                        module.pop("group")
                        task["ansible.builtin.template"] = module

                def run(options=None):
                    variables = {"elasticsearch_conf_dir": str(directory)}
                    if options is not None:
                        variables["elasticsearch_jvm_custom_parameters"] = options
                    play = [{
                        "name": "Test Elasticsearch JVM options",
                        "hosts": "localhost", "gather_facts": False,
                        "vars": variables, "tasks": tasks,
                        "handlers": [{"name": "Restart Elasticsearch",
                                      "ansible.builtin.debug": {"msg": "Restart requested"}}],
                    }]
                    path = directory / "play.yml"
                    path.write_text(yaml.safe_dump(play))
                    result = subprocess.run(
                        ["ansible-playbook", "-i", "localhost,", "-c", "local", str(path)],
                        capture_output=True, text=True, cwd=directory, timeout=60,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(heap.read_text(), "-Xms1g\n-Xmx1g\n")
                    return result.stdout

                self.assertIn("changed=0", run([]))
                run([FLAG, "-Dtest=true"])
                self.assertEqual(config.read_text().splitlines().count(FLAG), 1)
                self.assertIn("changed=0", run([FLAG, "-Dtest=true"]))
                run(["-Dtest=true"])
                self.assertNotIn(FLAG, config.read_text())
                for empty in ([], "", None):
                    run(FLAG)
                    self.assertIn(FLAG, config.read_text())
                    output = run(empty)
                    self.assertFalse(config.exists())
                    if not suffix:
                        self.assertIn("Restart requested", output)
                    self.assertIn("changed=0", run(empty))
