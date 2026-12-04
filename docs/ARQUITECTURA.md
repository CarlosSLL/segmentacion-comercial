# Arquitectura

```mermaid
flowchart LR
    I[INEGI: portada y API DENUE] --> W[Worker Python]
    V[systemd timer y path] --> W
    W --> S[(S3: capturas y modelos)]
    W --> P[(PostgreSQL: cortes e indicadores)]
    W --> K[K-Means general y detallado]
    K --> P
    K --> S
    B[Navegador React] --> N[Nginx / HTTPS]
    N -->|/api/| A[FastAPI v2 / Uvicorn]
    A --> P
    A -->|Mapa| S
    A -->|Agregados y pregunta| G[Gemini]
    A -.->|Señal local después de responder| V
```

EC2 alberga PostgreSQL, Nginx, FastAPI y el worker. S3 almacena archivos originales y artefactos entrenados. La API v2 consulta resultados; el worker prepara nuevas capturas. El asistente llama funciones Python autorizadas del backend, sin delegar SQL al modelo. El mapa lee S3 de manera independiente a las métricas.

## Frontend

`index.html` contiene el nodo de montaje y Vite carga `src/main.jsx`. `App.jsx` gestiona el menú en estado React y solicita estado, municipios y cortes en paralelo. `useQuery` serializa parámetros, muestra espera/error, permite reintento y cancela solicitudes anteriores con `AbortController`. Los GET construyen su query en `api.js` y los POST envían JSON del mismo origen. Vite reenvía `/api` a FastAPI local durante desarrollo.

- **Perfil municipal** fija clave, corte y límite de actividades. Mapa y LQ usan el ID de corte devuelto por el perfil. Los gráficos y tablas proceden de los agregados del backend.
- **Nichos y competencia** conserva los filtros confirmados y ordena resultados en el navegador. **Municipios similares** carga el universo del grupo o subgrupo y aplica filtro de actividad y orden localmente. `similares.js` devuelve nuevas filas y `resultadosCSV.js` escapa comillas. La tabla y el CSV reciben la misma selección.
- **Municipios clasificados** muestra modelos y grupos registrados; aplica subgrupo y búsqueda por nombre sobre sus miembros. **Fuentes y cortes** presenta cortes publicados y métricas disponibles.
- **ActivityPicker** espera 280 ms después de escribir, consulta el catálogo por texto y sector, conserva etiquetas de seleccionados y notifica códigos.
- **EstablishmentsMap** usa Leaflet y OpenStreetMap. Ajusta la vista a los puntos y libera el mapa al desmontar. Los nombres de los negocios se insertan como texto en los popups.
- **AsistenteIA** conserva carga, error, pregunta y respuesta para el contexto visible. Envía filtros y corte, cancela solicitudes que ya no son pertinentes y presenta evidencia, limitaciones y procedencia.
- **Widgets** concentra controles, alertas, tablas, barras y descargas. `styles.css` contiene reglas compartidas y adaptaciones por tamaño de pantalla.

El [inventario](ESTRUCTURA_REPOSITORIO.md) enlaza cada archivo.
