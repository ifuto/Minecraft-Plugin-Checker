"""python -m checker で実行するためのエントリポイント。"""

import sys

from .cli import main

sys.exit(main())
