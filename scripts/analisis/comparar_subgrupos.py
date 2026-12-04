"""Experimento de solo lectura sobre el grupo mayoritario del corte 4. Compara asignaciones de K-Means sobre proporciones, PCA y raíz cuadrada; imprime métricas calculadas en el espacio original."""


import numpy as np

from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import (
    silhouette_score,
    davies_bouldin_score,
    adjusted_rand_score,
)

from entrenar_subgrupos import cargar

# Carga exclusivamente datos publicados.
# No guarda modelos ni modifica PostgreSQL.
padre_id, grupo, municipios, subsectores, X = cargar(4)

# Experimento 1: PCA conservando al menos 95% de varianza.
pca = PCA(n_components=0.95, svd_solver="full")
X_pca = pca.fit_transform(X)

# Experimento 2: raíz cuadrada de proporciones.
# Para vectores que suman 1, las distancias euclidianas
# de estas raíces son proporcionales a Hellinger.
X_hellinger = np.sqrt(X)

print("\n=== REDUCCIÓN PCA ===")
print("Variables originales:", X.shape[1])
print("Componentes PCA:", X_pca.shape[1])
print(
    "Varianza conservada:",
    f"{sum(pca.explained_variance_ratio_) * 100:.2f}%"
)

modelos = [
    ("Original", X),
    ("PCA 95%", X_pca),
    ("Hellinger", X_hellinger),
]

print("\n=== COMPARACIÓN DE SUBGRUPOS ===")
print(
    f"{'K':<4} {'Modelo':<12} {'Sil. original':<16}"
    f"{'DB original':<14} {'ARI':<9} {'Tamaños'}"
)

for k in range(2, 9):
    resultados = []

    # Referencia con el método actual.
    base = KMeans(
        n_clusters=k,
        random_state=42,
        n_init=30
    ).fit_predict(X)

    for nombre, datos in modelos:
        km = KMeans(
            n_clusters=k,
            random_state=42,
            n_init=30
        )
        labels = km.fit_predict(datos)

        # Misma representación original para comparar.
        sil = silhouette_score(X, labels)
        db = davies_bouldin_score(X, labels)
        ari = adjusted_rand_score(base, labels)
        tamanos = sorted(np.bincount(labels).tolist())

        resultados.append(
            (nombre, sil, db, ari, tamanos)
        )

    for nombre, sil, db, ari, tamanos in resultados:
        print(
            f"{k:<4} {nombre:<12} {sil:<16.4f}"
            f"{db:<14.4f} {ari:<9.4f} {tamanos}"
        )

    print()

print("\nExperimento finalizado.")
print("No se modificaron PostgreSQL, S3 ni modelos publicados.")

