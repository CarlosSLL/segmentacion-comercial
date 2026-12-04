-- Complemento NO destructivo al esquema existente.
-- No elimina cortes, indicadores, modelos ni asignaciones previas.
-- El segundo nivel referencia un modelo general existente y conserva versiones por grupo padre.
BEGIN;
CREATE TABLE IF NOT EXISTS submodelos_ml (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    modelo_padre_id BIGINT NOT NULL REFERENCES modelos_ml(id),
    cluster_padre INTEGER NOT NULL CHECK (cluster_padre >= 0),
    version INTEGER NOT NULL CHECK (version >= 1),
    nivel_scian VARCHAR(20) NOT NULL DEFAULT 'subsector',
    numero_clusters INTEGER NOT NULL CHECK (numero_clusters >= 2),
    silhouette_score DOUBLE PRECISION,
    min_tamano INTEGER NOT NULL DEFAULT 5,
    ruta_modelo_s3 TEXT NOT NULL,
    fecha_entrenamiento TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (modelo_padre_id, cluster_padre, version)
);
CREATE TABLE IF NOT EXISTS subclusters_municipales (
    submodelo_id BIGINT NOT NULL REFERENCES submodelos_ml(id),
    clave_municipio CHAR(5) NOT NULL REFERENCES municipios(clave),
    numero_cluster INTEGER NOT NULL CHECK (numero_cluster >= 0),
    PRIMARY KEY (submodelo_id, clave_municipio)
);
CREATE INDEX IF NOT EXISTS idx_submodelos_padre
    ON submodelos_ml (modelo_padre_id, cluster_padre, version DESC);
CREATE INDEX IF NOT EXISTS idx_subclusters_numero
    ON subclusters_municipales (submodelo_id, numero_cluster);
COMMIT;
