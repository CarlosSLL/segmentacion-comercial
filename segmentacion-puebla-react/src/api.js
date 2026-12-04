/** Cliente HTTP y formatos de presentación. Usa rutas del origen actual para trabajar con el proxy de Vite o Nginx. */

// En desarrollo, Vite redirige /api a FastAPI (127.0.0.1:8000).
// En producción, Nginx hará el mismo proxy.
/** Construye la URL con parámetros presentes y admite AbortSignal. Devuelve el JSON o lanza un error presentable. */
export async function apiGet(path, params = {}, signal) {
  const url = new URL(path, window.location.origin)
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && String(value) !== '') {
      url.searchParams.set(key, String(value))
    }
  }
  const response = await fetch(url, {
    headers: { Accept: 'application/json' },
    signal,
  })
  return jsonResponse(response)
}

/** Envía un cuerpo JSON al backend y admite cancelación por AbortSignal. */
export async function apiPost(path, data, signal) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    signal,
  })
  return jsonResponse(response)
}

/** Propaga un detalle HTTP si es texto y recurre al código HTTP ante otras formas de error. */
async function jsonResponse(response) {
  if (!response.ok) {
    let detail = `Error HTTP ${response.status}`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch { /* conservar error HTTP */ }
    throw new Error(detail)
  }
  return response.json()
}

/** Formatea valores numéricos según es-MX. */
export const number = (value) => new Intl.NumberFormat('es-MX').format(Number(value || 0))
/** Formatea una participación al estilo es-MX con hasta dos decimales. */
export const pct = (value) => `${Number(value || 0).toLocaleString('es-MX', { maximumFractionDigits: 2 })}%`
