/** Serialización de filas a CSV para Widgets y pruebas de filtros. No realiza solicitudes ni descargas. */

/** Usa las columnas de la primera fila, escapa comillas y devuelve un CSV con CRLF. */
export function resultadosCSV(rows) {
  if (!rows?.length) return ''
  const cols = Object.keys(rows[0])
  return [cols.join(','), ...rows.map(r => cols.map(c => `"${String(r[c] ?? '').replaceAll('"', '""')}"`).join(','))].join('\r\n')
}
