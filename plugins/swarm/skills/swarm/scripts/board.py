#!/usr/bin/env python3
"""The board's entry point: `python3 board.py DIR ACTION …`, the name the hooks' guards know the engine by.

The engine is the `board` package beside this file, which `import board` finds before it: a folder with an
`__init__.py` comes before a module of the same name. No module of the package runs a command when it is run itself,
so no other command line reaches the engine past those guards.
"""
import sys

# The imports below would otherwise write __pycache__ into the plugin folder, which may be read-only. A cache elsewhere
# would be code any member could replace: the guards let a member write outside the repository.
sys.dont_write_bytecode = True
from board.commands import main  # noqa: E402

if __name__ == "__main__":
    try:
        main(sys.argv)
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"board: {error}")
