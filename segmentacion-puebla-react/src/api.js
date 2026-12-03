// En desarrollo, Vite redirige /api a FastAPI (127.0.0.1:8000).
// En producción, Nginx hará el mismo proxy.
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

export async function apiPost(path, data, signal) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    signal,
  })
  return jsonResponse(response)
}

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

export const number = (value) => new Intl.NumberFormat('es-MX').format(Number(value || 0))
export const pct = (value) => `${Number(value || 0).toLocaleString('es-MX', { maximumFractionDigits: 2 })}%`
