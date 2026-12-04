/** Selector reutilizable de clases SCIAN. Recibe valor y onChange, consulta actividades y maneja selección simple o múltiple. */

import React, { useEffect, useMemo, useState } from 'react'
import { Search, X, Check, LoaderCircle } from 'lucide-react'
import { apiGet, number } from '../api.js'

/** Buscador del catálogo SCIAN publicado. El código se mantiene como identificador interno. */
/** Busca por texto y sector, cancela búsquedas anteriores y devuelve códigos SCIAN al aplicar cambios. */
export default function ActivityPicker({ value, onChange, multiple = false, label = 'Actividad económica', maxSelected = 30 }) {
  const selected = useMemo(() => multiple ? (Array.isArray(value) ? value : []) : (value ? [value] : []), [multiple, value])
  const [texto, setTexto] = useState('')
  const [debounced, setDebounced] = useState('')
  const [open, setOpen] = useState(false)
  const [options, setOptions] = useState([])
  const [cache, setCache] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [sector, setSector] = useState('')
  const [sectores, setSectores] = useState([])

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(texto.trim()), 280)
    return () => clearTimeout(timer)
  }, [texto])

  useEffect(() => {
    const ctrl = new AbortController()
    apiGet('/api/v1/sectores', {}, ctrl.signal).then(r => { if (!ctrl.signal.aborted) setSectores(r.sectores || []) }).catch(() => {})
    return () => ctrl.abort()
  }, [])

  useEffect(() => {
    const ctrl = new AbortController()
    setLoading(true)
    setError('')
    apiGet('/api/v1/actividades', { buscar: debounced, sector, limite: 30 }, ctrl.signal)
      .then(data => {
        if (!ctrl.signal.aborted) {
          setOptions(data.actividades || [])
          setCache(old => ({ ...old, ...Object.fromEntries((data.actividades || []).map(a => [a.codigo, a])) }))
        }
      })
      .catch(e => { if (!ctrl.signal.aborted) setError(e.message) })
      .finally(() => { if (!ctrl.signal.aborted) setLoading(false) })
    return () => ctrl.abort()
  }, [debounced, sector])

  // Para mostrar nombres de selecciones iniciales, aunque no estén entre las sugerencias populares.
  useEffect(() => {
    const missing = selected.filter(x => !cache[x])
    if (!missing.length) return
    const ctrl = new AbortController()
    Promise.all(missing.map(code => apiGet('/api/v1/actividades', { buscar: code, limite: 1 }, ctrl.signal)))
      .then(res => { if (!ctrl.signal.aborted) setCache(old => ({ ...old, ...Object.fromEntries(res.flatMap(r => r.actividades || []).map(a => [a.codigo, a])) })) })
      .catch(() => {})
    return () => ctrl.abort()
  }, [selected.join(','), Object.keys(cache).join(',')])

  function choose(a) {
    if (multiple) {
      if (selected.includes(a.codigo) || selected.length >= maxSelected) return
      onChange([...selected, a.codigo])
    } else {
      onChange(a.codigo)
    }
    setTexto('')
    setOpen(false)
    setCache(old => ({ ...old, [a.codigo]: a }))
  }

  function remove(code) {
    if (multiple) onChange(selected.filter(c => c !== code))
    else onChange('')
  }

  return <div className="activity-field">
    <label className="activity-title" htmlFor={multiple ? 'buscar-actividades' : `buscar-actividad-${label.replace(/\W/g, '')}`}>{label}</label>
    {selected.length > 0 && <div className="activity-selected" aria-label="Actividades seleccionadas">
      {selected.map(code => <span className="activity-tag" key={code}>
        <span>{cache[code]?.descripcion || `Clase ${code}`} <small>· {code}</small></span>
        <button type="button" aria-label={`Quitar actividad ${code}`} onClick={() => remove(code)}><X size={14}/></button>
      </span>)}
    </div>}
    <select className="sector-filter" aria-label="Filtrar actividades por sector económico" value={sector} onChange={e => {setSector(e.target.value); setOpen(true)}}>
      <option value="">Todos los sectores económicos</option>
      {sectores.map(s => <option key={s.codigo} value={s.codigo}>{s.nombre}</option>)}
    </select>
    <div className="activity-search-box">
      <Search size={18}/>
      <input id={multiple ? 'buscar-actividades' : `buscar-actividad-${label.replace(/\W/g, '')}`} value={texto}
        onChange={e => { setTexto(e.target.value); setOpen(true) }}
        onFocus={() => setOpen(true)}
        onKeyDown={e => { if (e.key === 'Escape') setOpen(false); if (e.key === 'Enter' && open && options.length) { e.preventDefault(); choose(options[0]) } }}
        placeholder="Ej. ferreterías, abarrotes, panaderías…"
        autoComplete="off" aria-expanded={open} aria-label={`Buscar ${label.toLowerCase()} por nombre`}/>
      {loading && <LoaderCircle size={16} className="spin"/>}
    </div>
    {open && <div className="activity-dropdown">
      <div className="activity-dropdown-head"><strong>{debounced ? 'Coincidencias' : 'Actividades frecuentes'}</strong><button type="button" onClick={() => setOpen(false)}>Cerrar</button></div>
      {error ? <p className="activity-feedback">{error}</p> : options.length ? options.map(a => <button
        type="button" className="activity-option" key={a.codigo} onClick={() => choose(a)} disabled={selected.includes(a.codigo) && multiple}>
        <span className="activity-option-main"><strong>{a.descripcion}</strong><small>{a.sector_nombre} · SCIAN {a.codigo}</small></span>
        <span className="activity-option-count">{selected.includes(a.codigo) ? <Check size={15}/> : number(a.establecimientos)}</span>
      </button>) : <p className="activity-feedback">No se encontraron actividades con ese nombre.</p>}
    </div>}
    <small className="activity-hint">Escribe el nombre del giro; el código SCIAN se selecciona automáticamente. {multiple && `${selected.length}/${maxSelected} seleccionados.`}</small>
  </div>
}
