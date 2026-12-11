"""Ponto de entrada. A janela não abre aqui: quem abre é o menu da bandeja."""

from __future__ import annotations

import multiprocessing
import sys


def main() -> None:
    from gerenciador.app import run

    run()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except Exception:
        import logging

        logging.getLogger(__name__).exception("Falha fatal")
        sys.exit(1)
