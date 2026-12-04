"""Lanzador de compatibilidad para scripts.analisis.auditar_calidad."""

from runpy import run_module


if __name__ == "__main__":
    run_module("scripts.analisis.auditar_calidad", run_name="__main__", alter_sys=True)
