#!/usr/bin/env python3
"""Initialize the database schema."""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database.engine import init_db_sync


def main():
    print("Creating database tables...")
    init_db_sync()
    print("Done.")


if __name__ == "__main__":
    main()
