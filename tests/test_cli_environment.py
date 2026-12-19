import os, subprocess, tempfile, unittest
from pathlib import Path

class CLIEnvironmentTests(unittest.TestCase):
 def test_cli_ignores_an_unrelated_virtualenv_python(self):
  root=Path(__file__).resolve().parents[1]
  with tempfile.TemporaryDirectory(dir='/home/user/.hermes/cache/scratch') as folder:
   fake=Path(folder)/'python3';fake.write_text('#!/bin/sh\nprintf WRONG_INTERPRETER\nexit 17\n');fake.chmod(0o755)
   env=dict(os.environ,PATH=folder+':'+os.environ['PATH'])
   p=subprocess.run([str(root/'overlay-cli'),'--help'],env=env,capture_output=True,text=True)
   self.assertEqual(p.returncode,0)
   self.assertIn('--prompt',p.stdout)
   self.assertNotIn('WRONG_INTERPRETER',p.stdout)

if __name__=='__main__':unittest.main()
