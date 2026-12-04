from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
FLAG = "-XX:-UseBASE64Intrinsics"


class TestLogstashJvmOptions(unittest.TestCase):
    def test_custom_options_follow_desired_state(self):
        tasks = yaml.safe_load((ROOT / "roles/logstash/tasks/main.yml").read_text())
        task = next(t for t in tasks if t.get("name") == "Set Logstash custom JVM options")
        with tempfile.TemporaryDirectory(prefix="logstash-jvm-test-") as name:
            directory = Path(name)
            config = directory / "jvm.options"
            original = "# Package defaults\n-Xms1g\n-Xmx1g\n"
            config.write_text(original)
            module = next(key for key in task if key.startswith("ansible.builtin."))
            task[module]["path"] = str(config)

            def run(options):
                play = [{
                    "name": "Test Logstash JVM options",
                    "hosts": "localhost",
                    "gather_facts": False,
                    "vars": {
                        "logstash_jvm_custom_parameters": options,
                        "logstash_config_backup": True,
                    },
                    "tasks": [task],
                    "handlers": [{
                        "name": "Restart Logstash",
                        "ansible.builtin.debug": {"msg": "Restart requested"},
                    }],
                }]
                path = directory / "play.yml"
                path.write_text(yaml.safe_dump(play))
                result = subprocess.run(
                    ["ansible-playbook", "-i", "localhost,", "-c", "local", str(path)],
                    capture_output=True, text=True, cwd=directory, timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(config.read_text().startswith(original))
                return result.stdout

            self.assertNotIn(FLAG, config.read_text().splitlines())
            self.assertIn("changed=0", run([]))
            self.assertIn("Restart requested", run([FLAG, "-Dlogstash.jvm.test=true"]))
            self.assertEqual(config.read_text().splitlines().count(FLAG), 1)
            self.assertIn("-Dlogstash.jvm.test=true", config.read_text().splitlines())
            self.assertTrue(list(directory.glob("jvm.options.*")))
            unchanged = run([FLAG, "-Dlogstash.jvm.test=true"])
            self.assertIn("changed=0", unchanged)
            self.assertNotIn("Restart requested", unchanged)
            self.assertIn("Restart requested", run(["-Dlogstash.jvm.test=true"]))
            self.assertNotIn(FLAG, config.read_text().splitlines())
            self.assertIn("-Dlogstash.jvm.test=true", config.read_text().splitlines())
            self.assertIn("Restart requested", run([]))
            self.assertEqual(config.read_text(), original)
            unchanged = run([])
            self.assertIn("changed=0", unchanged)
            self.assertNotIn("Restart requested", unchanged)


if __name__ == "__main__":
    unittest.main()
