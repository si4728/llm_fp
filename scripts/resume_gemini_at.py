#!/usr/bin/env python3
"""Wait until the specified Korea time, then resume the frozen paper evaluation."""
import argparse
from datetime import datetime
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import time
from zoneinfo import ZoneInfo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--at', default='2026-11-09T17:00:00',
                        help='Start time in Asia/Seoul (past times start immediately).')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    target = datetime.fromisoformat(args.at)
    if target.tzinfo is None:
        target = target.replace(tzinfo=ZoneInfo('Asia/Seoul'))
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, RUN_SUFFIX='paper-eval-v1', REPEATS='5', PYTHONUNBUFFERED='1')
    # Use the interpreter running this launcher, including an activated virtualenv.
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
    command = ['bash', 'scripts/run_paper_evaluation.sh', 'gemini']
    print(f'Start: {target.isoformat()}; resume paper-eval-v1, A-D, 5 repeats', flush=True)
    if args.dry_run:
        print('Dry run: no API calls, no waiting, no result changes.')
        return 0
    if not (env.get('GEMINI_API_KEY') or env.get('GOOGLE_API_KEY')):
        parser.error('Set GEMINI_API_KEY or GOOGLE_API_KEY in the launching terminal first.')
    log_dir = root / 'results/logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / 'gemini-paper-eval-v1.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another scheduled Gemini paper-evaluation launcher is active.')
        while (remaining := target.timestamp() - time.time()) > 0:
            time.sleep(min(remaining, 30))
        log_path = log_dir / 'gemini-paper-eval-v1.log'
        print(f'Resuming now; log: {log_path}', flush=True)
        with log_path.open('a', buffering=1) as log:
            log.write(f'\nScheduled resume: {datetime.now(ZoneInfo("Asia/Seoul")).isoformat()}\n')
            result = subprocess.run(command, cwd=root, env=env,
                                    stdout=log, stderr=subprocess.STDOUT)
            log.write(f'Process exit code: {result.returncode}\n')
        return result.returncode


if __name__ == '__main__':
    sys.exit(main())
