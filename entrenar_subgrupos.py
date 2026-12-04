"""Compatibilidad con el entrenador ubicado en ml.subgrupos."""

if __name__ == "__main__":
    from runpy import run_module

    run_module("ml.subgrupos.entrenar_subgrupos", run_name="__main__", alter_sys=True)
else:
    import sys

    from ml.subgrupos import entrenar_subgrupos as implementacion

    # El worker y las pruebas comparten el objeto módulo con el import nuevo.
    sys.modules[__name__] = implementacion
