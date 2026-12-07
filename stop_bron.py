"""Gracefully stop the local app started by start_bron.py."""
from scripts.local_starter import main


if __name__ == '__main__':
    raise SystemExit(main(['--stop']))
