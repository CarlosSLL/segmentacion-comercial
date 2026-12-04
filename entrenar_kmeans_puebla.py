"""Compatibilidad con el entrenador ubicado en ml.general."""

if __name__ == "__main__":
    from runpy import run_module

    run_module("ml.general.entrenar_kmeans_puebla", run_name="__main__", alter_sys=True)
else:
    import sys

    from ml.general import entrenar_kmeans_puebla as implementacion

    # El worker y las pruebas comparten el objeto módulo con el import nuevo.
    sys.modules[__name__] = implementacion
