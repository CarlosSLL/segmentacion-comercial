/** Componentes visuales compartidos para filtros, indicadores, tablas, resultados vacíos y CSV. */

import React from 'react'
import { AlertCircle, LoaderCircle, Search, ChevronDown, BarChart3, Database, ArrowUpRight } from 'lucide-react'
import { resultadosCSV } from '../resultadosCSV.js'
import { number, pct } from '../api.js'

/** Presenta la espera de una solicitud. */
export function Loading({ text = 'Consultando datos...' }) {
  return <div className="message-panel"><LoaderCircle size={21} className="spin" /><span>{text}</span></div>
}
/** Presenta el error y agrega reintento si se proporciona un controlador. */
export function ErrorMessage({ message, onRetry }) {
  return <div className="message-panel error"><AlertCircle size={19} /><span>{message}</span>{onRetry && <button className="text-button" onClick={onRetry}>Reintentar</button>}</div>
}
/** Describe un resultado válido sin filas. */
export function Empty({ title = 'Sin resultados', description = 'Intenta con otros filtros.' }) {
  return <div className="empty-state"><Search size={25}/><strong>{title}</strong><p>{description}</p></div>
}
/** Presenta el título y la descripción del módulo. */
export function Heading({ eyebrow, title, description, action }) {
  return <header className="section-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1>{description && <p>{description}</p>}</div>{action}</header>
}
/** Agrupa el contenido y una acción opcional en una sección. */
export function Panel({ title, subtitle, children, action, className = '' }) {
  return <section className={`panel ${className}`}><header className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</header>{children}</section>
}
/** Presenta un valor de resumen con etiqueta e icono. */
export function Statistic({ icon: Icon, label, value, sub, tint = 'mint' }) {
  return <div className="stat-card"><div className={`stat-icon ${tint}`}><Icon size={20}/></div><span>{label}</span><strong>{value}</strong>{sub && <small>{sub}</small>}</div>
}
/** Asocia etiqueta y ayuda al control hijo. */
export function Field({ label, children, hint }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
}
/** Muestra el catálogo y notifica la clave elegida. */
export function MunicipalitySelect({ value, onChange, municipalities = [], id = 'municipio' }) {
  return <select id={id} value={value} onChange={e => onChange(e.target.value)} aria-label="Municipio">
    <option value="">Selecciona un municipio</option>
    {municipalities.map(m => <option key={m.clave} value={m.clave}>{m.nombre}</option>)}
  </select>
}
/** Muestra cortes publicados; cadena vacía representa el vigente. */
export function CutSelect({ value, onChange, cuts = [] }) {
  return <select aria-label="Corte publicado" value={value} onChange={e => onChange(e.target.value)}>
    <option value="">Más reciente</option>
    {cuts.map(c => <option value={c.id} key={c.id}>{c.periodo} · corte {c.id}</option>)}
  </select>
}
/** Presenta las primeras filas y permite expandir la tabla. Reinicia la expansión al cambiar los datos. */
export function ResultsTable({ rows = [], limit = 12, showPercentage = true, emptyMessage = 'No hay registros para estos filtros.' }) {
  const [showAll, setShowAll] = React.useState(false)
  React.useEffect(() => { setShowAll(false) }, [rows])
  if (!rows.length) return <Empty description={emptyMessage}/>
  return <><div className="table-scroll"><table className="data-table"><thead><tr><th>Municipio</th><th className="numeric">Establecimientos</th>{showPercentage && <th className="numeric">% municipal</th>}</tr></thead><tbody>
    {(showAll ? rows : rows.slice(0, limit)).map((r, i) => <tr key={r.clave || `${r.municipio}-${i}`}>
      <td><span className="row-number">{i + 1}.</span> {r.municipio}</td>
      <td className="numeric bold-number">{number(r.cantidad)}</td>
      {showPercentage && <td className="numeric">{pct(r.porcentaje)}</td>}
    </tr>)}
  </tbody></table></div>
  {rows.length > limit && <button className="more-button" onClick={() => setShowAll(v => !v)}>{showAll ? 'Ver menos' : `Mostrar los ${rows.length} municipios`} <ChevronDown size={16} className={showAll ? 'rotated' : ''}/></button>}
  </>
}
/** Representa las principales clases y escala sus barras respecto del máximo visible. */
export function ProfileBars({ activities = [], limit = 8 }) {
  if (!activities.length) return <Empty />
  const top = activities.slice(0, limit)
  const max = Math.max(1, ...top.map(d => Number(d.cantidad)))
  return <div className="profile-bars">{top.map((a, i) => <div key={a.codigo_scian} className="profile-bar-row">
    <div className="profile-bar-name"><span className="bar-code">{a.codigo_scian}</span><span title={a.descripcion}>{a.descripcion}</span><strong>{number(a.cantidad)}</strong></div>
    <div className="track"><div className="fill" style={{width: `${Math.max(1, Number(a.cantidad) / max * 100)}%`}}/></div>
  </div>)}</div>
}
/** Exporta las filas recibidas con un archivo descargable en el navegador. */
export function ExportCSV({ rows, filename = 'datos-puebla.csv' }) {
  /** Crea la URL temporal de los datos exportables y la revoca después de iniciar la descarga. */
  function download() {
    if (!rows?.length) return
    const csv = resultadosCSV(rows)
    const blob = new Blob(['\ufeff', csv], { type: 'text/csv;charset=utf-8;' })
    const href = URL.createObjectURL(blob)
    const a = document.createElement('a'); a.href=href; a.download=filename; a.click()
    URL.revokeObjectURL(href)
  }
  return <button className="secondary-button" disabled={!rows?.length} onClick={download}><ArrowUpRight size={15}/> Exportar CSV</button>
}
