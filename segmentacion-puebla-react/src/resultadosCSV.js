export function resultadosCSV(rows) {
  if (!rows?.length) return ''
  const cols = Object.keys(rows[0])
  return [cols.join(','), ...rows.map(r => cols.map(c => `"${String(r[c] ?? '').replaceAll('"', '""')}"`).join(','))].join('\r\n')
}
