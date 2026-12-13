"""Check the pipeline and MoonRead without provider calls or publication."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
MACHINE = re.compile(rb'(?<![A-Za-z])[A-Z]:[/\\]|/Users/[A-Za-z]|/home/[A-Za-z]')
# Exact names and LF-normalized bytes of the 376 historical reports/research
# containing machine paths at archive/pre-lean. No new or edited file qualifies.
HISTORY = 'a4676d322a834e58db540b9b47eba9c2cd16b7069571cb162b7615cb9415e039'


def protected(path: Path) -> bool:
    private = {'.secrets.zsh', '.ssh', '.clasprc.json', 'vault', 'data',
               'private', 'private-data', 'private_data'}
    return any(part.lower().startswith('.env') or part.lower() in private for part in path.parts)


def path_errors(root: Path) -> list[str]:
    errors, history, records = [], [], []
    entries = subprocess.check_output(['git', 'ls-files', '--stage', '-z'], cwd=root)
    for entry in entries.split(b'\0')[:-1]:
        meta, raw = entry.split(b'\t', 1)
        relative = Path(os.fsdecode(raw))
        if not meta.startswith(b'100') or protected(relative):
            continue
        path = root / relative
        if any((root / parent).is_symlink() for parent in reversed(relative.parents)) or path.is_symlink():
            continue
        data = path.read_bytes()
        if b'\0' in data or not (match := MACHINE.search(data)):
            continue
        line = data.count(b'\n', 0, match.start()) + 1
        location = f'{relative.as_posix()}:{line}'
        if {'07_Reports', '01_Research_Log'}.intersection(relative.parts):
            records.append(raw + b'\0' + sha256(data.replace(b'\r\n', b'\n')).digest())
            history.append(location)
        else:
            errors.append(location)
    if sha256(b''.join(sorted(records))).hexdigest() != HISTORY:
        errors.extend(history)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reader', action='store_true', help='also build the snapshot and run Playwright')
    args = parser.parse_args()
    errors = path_errors(ROOT)
    if errors:
        for location in errors:
            print('Machine path:', location, file=sys.stderr)
        return 1
    os.environ['NEXT_TELEMETRY_DISABLED'] = '1'
    python = sys.executable
    dse = ROOT / 'Deep Sea Embers'
    subprocess.run([python, '-m', 'unittest', 'discover', '-b'], cwd=ROOT, check=True)
    subprocess.run([python, '-m', 'unittest', 'discover', '-s', 'scripts'], cwd=ROOT, check=True)
    subprocess.run([python, 'scripts/workspace_health.py', 'check'], cwd=ROOT, check=True)
    subprocess.run([python, '-m', 'unittest', 'test_fanfiction_jina_adapter'], cwd=dse, check=True)
    subprocess.run([python, 'test_translation.py'], cwd=dse, check=True)
    tasks = ['test:generate', 'lint']
    if args.reader:
        tasks.extend(['build', 'test:reader'])
    for task in tasks:
        subprocess.run(['npm.cmd' if os.name == 'nt' else 'npm', 'run', task], cwd=ROOT / 'MoonRead', check=True)
    print('PASS: verify')
    return 0


if __name__ == '__main__':
    sys.exit(main())
