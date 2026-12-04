
-- Base de datos: segmentacion_puebla
-- Tablas para los requisitos RF-01 a RF-09

-- La transacción agrupa el DDL de catálogo, cortes, registros, indicadores y modelos generales.
BEGIN;

-- 1. Municipios de Puebla
CREATE TABLE IF NOT EXISTS municipios (
    clave CHAR(5) PRIMARY KEY,
    nombre VARCHAR(150) NOT NULL,
    CHECK (clave ~ '^21[0-9]{3}$')
);

-- 2. Actividades económicas SCIAN (clases)
CREATE TABLE IF NOT EXISTS actividades_scian (
    codigo VARCHAR(6) PRIMARY KEY,
    descripcion TEXT NOT NULL,
    CHECK (codigo ~ '^[0-9]{6}$')
);

-- 3. Cortes históricos del DENUE
CREATE TABLE IF NOT EXISTS cortes_denue (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    periodo VARCHAR(20) NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    fecha_publicacion DATE,
    url_fuente TEXT NOT NULL,
    ruta_s3 TEXT,
    sha256 VARCHAR(64) UNIQUE,
    estado VARCHAR(20) NOT NULL DEFAULT 'detectado',
    fecha_importacion TIMESTAMPTZ DEFAULT NOW(),
    CHECK (revision >= 1),
    CHECK (estado IN (
        'detectado', 'descargando', 'validando',
        'procesando', 'publicado', 'error'
    )),
    UNIQUE (periodo, revision)
);

-- 4. Establecimientos registrados por corte
CREATE TABLE IF NOT EXISTS establecimientos_corte (
    corte_id BIGINT NOT NULL
        REFERENCES cortes_denue(id),
    id_denue VARCHAR(40) NOT NULL,
    nombre TEXT,
    clave_municipio CHAR(5) NOT NULL
        REFERENCES municipios(clave),
    codigo_scian VARCHAR(6) NOT NULL
        REFERENCES actividades_scian(codigo),
    PRIMARY KEY (corte_id, id_denue)
);

-- 5. Conteos y porcentajes precalculados
CREATE TABLE IF NOT EXISTS indicadores_municipales (
    corte_id BIGINT NOT NULL
        REFERENCES cortes_denue(id),
    clave_municipio CHAR(5) NOT NULL
        REFERENCES municipios(clave),
    codigo_scian VARCHAR(6) NOT NULL
        REFERENCES actividades_scian(codigo),
    cantidad INTEGER NOT NULL CHECK (cantidad >= 0),
    porcentaje NUMERIC(7,4) NOT NULL
        CHECK (porcentaje BETWEEN 0 AND 100),
    PRIMARY KEY (corte_id, clave_municipio, codigo_scian)
);

-- 6. Versiones de modelos entrenados
CREATE TABLE IF NOT EXISTS modelos_ml (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    corte_id BIGINT NOT NULL
        REFERENCES cortes_denue(id),
    version INTEGER NOT NULL DEFAULT 1,
    algoritmo VARCHAR(40) NOT NULL DEFAULT 'KMeans',
    numero_clusters INTEGER NOT NULL
        CHECK (numero_clusters >= 2),
    silhouette_score DOUBLE PRECISION,
    ruta_modelo_s3 TEXT,
    fecha_entrenamiento TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (corte_id, version)
);

-- 7. Grupo asignado a cada municipio
CREATE TABLE IF NOT EXISTS clusters_municipales (
    modelo_id BIGINT NOT NULL
        REFERENCES modelos_ml(id),
    clave_municipio CHAR(5) NOT NULL
        REFERENCES municipios(clave),
    numero_cluster INTEGER NOT NULL
        CHECK (numero_cluster >= 0),
    PRIMARY KEY (modelo_id, clave_municipio)
);

-- 8. Registro de ejecuciones y errores
CREATE TABLE IF NOT EXISTS importaciones_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    corte_id BIGINT REFERENCES cortes_denue(id),
    estado VARCHAR(20) NOT NULL,
    mensaje TEXT,
    fecha_inicio TIMESTAMPTZ DEFAULT NOW(),
    fecha_fin TIMESTAMPTZ
);

-- Índices para acelerar las consultas
CREATE INDEX IF NOT EXISTS idx_establecimientos_busqueda
ON establecimientos_corte (
    corte_id, clave_municipio, codigo_scian
);

CREATE INDEX IF NOT EXISTS idx_indicadores_giro
ON indicadores_municipales (
    corte_id, codigo_scian, cantidad DESC
);

CREATE INDEX IF NOT EXISTS idx_clusters_grupo
ON clusters_municipales (
    modelo_id, numero_cluster
);

COMMIT;
