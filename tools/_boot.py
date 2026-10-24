"""Put the project root on sys.path so every tool can `import ndt` from any folder."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def run(main):
    """Run a tool's main(), turning NDTError into one plain line and exit code 1."""
    from ndt.util import NDTError
    try:
        code = main()
    except NDTError as e:
        print("%s: %s" % (os.path.basename(sys.argv[0]), e), file=sys.stderr)
        code = 1
    except KeyboardInterrupt:
        print("stopped.", file=sys.stderr)
        code = 1
    sys.exit(code or 0)
