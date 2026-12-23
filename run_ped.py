"""PyInstaller entry point for the PED desktop application."""
import sys

from ped.__main__ import main


if __name__ == "__main__":
    sys.exit(main())
