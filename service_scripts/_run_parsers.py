"""Run the four store scrapers sequentially or in parallel."""

import argparse
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PARSER_DIR = PROJECT_ROOT / 'parsers'
PARSERS = (
    'chizhik_shop_scraper.py',
    'magnit_shop_sraper.py',
    '5ka_shop_scraper.py',
    'lenta_shop_scraper.py'
)


def run_parallel():
    processes = {}
    try:
        for filename in PARSERS:
            script = PARSER_DIR / filename
            print(f'Starting {filename}', flush=True)
            processes[filename] = subprocess.Popen([sys.executable, '-u', str(script)], cwd=PROJECT_ROOT)

        status = 0
        for filename, process in processes.items():
            code = process.wait()
            print(f'{filename} finished (exit code {code}).', flush=True)
            if code and not status:
                status = code if code > 0 else 128 - code
        return status
    finally:
        for process in processes.values():
            if process.poll() is None:
                process.terminate()
        for process in processes.values():
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parallel', action='store_true', help='Launch all four scrapers at once.')
    args = parser.parse_args()
    missing = [name for name in PARSERS if not (PARSER_DIR / name).is_file()]
    if missing:
        parser.error(f"Missing files in {PARSER_DIR}: {', '.join(missing)}")
    if args.parallel:
        return run_parallel()

    for index, filename in enumerate(PARSERS, start=1):
        script = PARSER_DIR / filename
        print(f'[{index}/{len(PARSERS)}] Starting {filename}', flush=True)
        result = subprocess.run([sys.executable, '-u', str(script)], cwd=PROJECT_ROOT)
        if result.returncode:
            print(f'{filename} failed (exit code {result.returncode}). Stopping.', file=sys.stderr, flush=True)
            return result.returncode if result.returncode > 0 else 128 - result.returncode
        print(f'[{index}/{len(PARSERS)}] Completed {filename}', flush=True)

    print('All parsers completed successfully.', flush=True)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
