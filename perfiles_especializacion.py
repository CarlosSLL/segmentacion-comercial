"""Lanzador de compatibilidad para scripts.analisis.perfiles_especializacion."""

from runpy import run_module


if __name__ == "__main__":
    run_module("scripts.analisis.perfiles_especializacion", run_name="__main__", alter_sys=True)
