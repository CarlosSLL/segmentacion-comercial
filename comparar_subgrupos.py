"""Lanzador de compatibilidad para scripts.analisis.comparar_subgrupos."""

from runpy import run_module


if __name__ == "__main__":
    run_module("scripts.analisis.comparar_subgrupos", run_name="__main__", alter_sys=True)
