"""Run the three store scrapers sequentially with the current Python interpreter."""

import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
PARSERS = (
    'chizhik_shop_scraper_Rev2.py',
    'magnit_shop_sraper_Rev2.py',
    '5ka_shop_scraper_Rev2.py',
)


def main():
    for index, filename in enumerate(PARSERS, start=1):
        script = PROJECT_ROOT / 'parsers' / filename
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
