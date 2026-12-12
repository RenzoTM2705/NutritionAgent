"""Entry point del ejecutable de NutricionAgent.

Por defecto abre la aplicación de escritorio. Para usar la CLI desde el
mismo ejecutable, define NUTRICIONAGENT_CLI=1 en el entorno.
"""

from __future__ import annotations

import os
import sys


def main() -> int:
    if os.getenv("NUTRICIONAGENT_CLI", "").strip() == "1":
        from app.main import run as cli_run

        return cli_run()

    from app.desktop import main as desktop_main

    return desktop_main()


if __name__ == "__main__":
    sys.exit(main())
