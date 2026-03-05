import json
import shutil
import subprocess
import unittest
from pathlib import Path


class TestCppRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_root = Path(__file__).resolve().parents[1]
        cls.build_dir = cls.repo_root / '.test_tmp' / 'cpp_build'
        if cls.build_dir.exists():
            shutil.rmtree(cls.build_dir, ignore_errors=True)
        cls.build_dir.mkdir(parents=True, exist_ok=True)

        src_dir = cls.repo_root / 'runtime_cpp'
        cfg = subprocess.run(
            ['cmake', '-S', str(src_dir), '-B', str(cls.build_dir), '-DCMAKE_BUILD_TYPE=Release'],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        if cfg.returncode != 0:
            raise AssertionError(f'cmake configure failed:\n{cfg.stdout}\n{cfg.stderr}')

        build = subprocess.run(
            ['cmake', '--build', str(cls.build_dir), '--config', 'Release'],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        if build.returncode != 0:
            raise AssertionError(f'cmake build failed:\n{build.stdout}\n{build.stderr}')

        candidates = [
            cls.build_dir / 'pal4_runtime.exe',
            cls.build_dir / 'pal4_runtime',
            cls.build_dir / 'Release' / 'pal4_runtime.exe',
            cls.build_dir / 'Release' / 'pal4_runtime',
        ]
        exe = None
        for c in candidates:
            if c.exists():
                exe = c
                break
        if exe is None:
            raise AssertionError('pal4_runtime executable not found after build')
        cls.exe = exe

    def test_list_functions_exposes_newgame(self):
        proc = subprocess.run(
            [str(self.exe), 'list-functions', 'samples/script/script.csb'],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        names = {f['name'] for f in payload.get('functions', [])}
        self.assertIn('NewGame', names)

    def test_run_newgame_generates_trace(self):
        out = self.build_dir / 'newgame_trace.json'
        if out.exists():
            out.unlink()
        proc = subprocess.run(
            [
                str(self.exe),
                'run',
                'samples/script/script.csb',
                '--function-name',
                'NewGame',
                '--max-steps',
                '3000',
                '--trace',
                str(out),
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(out.exists())
        payload = json.loads(out.read_text(encoding='utf-8'))
        events = payload.get('events', [])
        self.assertGreater(len(events), 0)
        self.assertTrue(any(ev.get('api_id') == -19 for ev in events))

    def test_disasm_newgame_contains_function_and_api(self):
        proc = subprocess.run(
            [
                str(self.exe),
                'disasm',
                'samples/script/script.csb',
                '--function-name',
                'NewGame',
                '--max-instructions',
                '300',
            ],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('PAL4 Script Disasm', proc.stdout)
        self.assertIn('function NewGame', proc.stdout)
        self.assertIn('CALL_EXT -19 (StringBuffer_CreateWithCString)', proc.stdout)


if __name__ == '__main__':
    unittest.main()
