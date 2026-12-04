/** Transformación local de comparables para la tabla y la exportación. No cambia el grupo asignado en el backend. */

/** Devuelve una lista nueva filtrada por presencia del giro y ordenada por cantidad o porcentaje. */
export function filtrarSimilares(municipios, filtro, orden) {
  const visibles = municipios.filter(({ cantidad }) =>
    filtro === 'todos' || (Number(cantidad) > 0) === (filtro === 'con_actividad'))
  return visibles.sort((a, b) =>
    Number(b[orden]) - Number(a[orden]) ||
    Number(b.cantidad) - Number(a.cantidad) ||
    a.municipio.localeCompare(b.municipio, 'es-MX'))
}
