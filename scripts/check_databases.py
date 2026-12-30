"""Connection smoke test for the three read-only databases (does not expose credentials)."""
from pathlib import Path
import os
import sys
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from check_part_usage import load_settings, connect_edwh, connect_postgres


def main():
    env = Path(os.environ.get('DOCUMENT_ASSETS_ENV_FILE', str(ROOT / '.env')))
    try:
        config, routing = load_settings(env)
        for label, maker in (
            ('Oracle EDWH', lambda: connect_edwh(config)),
            ('MX Global PostgreSQL', lambda: connect_postgres(config, 'MX_GLOBAL_DB')),
            ('OEE PostgreSQL', lambda: connect_postgres(config, 'OEE_SMF_DB')),
        ):
            with closing(maker()):
                print(f'{label}: connection successful')
        print(f'Routing table configured: {routing}')
        return 0
    except Exception as exc:
        print(f'Connection check failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
