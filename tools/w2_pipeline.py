"""W1.5 Compatibility command. Always check the complete current schema."""

import sys

from w3_pipeline import main

if __name__ == "__main__":
    raise SystemExit(main([a for a in sys.argv[1:] if a != "--check-compose-stack"]))
