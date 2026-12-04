/** Ensamblaje de pantallas y navegación local. Obtiene datos con apiGet, mantiene filtros y presenta los componentes compartidos. */

import React, { useEffect, useState } from 'react'
import {
  Activity, AlertCircle, ArrowRight, BarChart3, CheckCircle2, ChevronRight,
  CircleHelp, Database, GitBranch, LayoutDashboard, ListFilter,
  MapPinned, Menu, RefreshCw, Search, ShieldCheck, Warehouse, X,
} from 'lucide-react'
import { apiGet, number, pct } from './api.js'
import { filtrarSimilares } from './similares.js'
import EstablishmentsMap from './components/EstablishmentsMap.jsx'
import AsistenteIA from './components/AsistenteIA.jsx'
import ActivityPicker from './components/ActivityPicker.jsx'
import {
  Loading, ErrorMessage, Empty, Heading, Panel, Statistic, Field,
  MunicipalitySelect, CutSelect, ResultsTable, ProfileBars, ExportCSV,
} from './components/Widgets.jsx'

const NAV = [
  { id: 'inicio', label: 'Panel general', icon: LayoutDashboard },
  { id: 'perfil', label: 'Perfil municipal', icon: MapPinned },
  { id: 'nichos', label: 'Nichos y competencia', icon: Search },
  { id: 'similares', label: 'Municipios similares', icon: GitBranch },
  { id: 'segmentacion', label: 'Municipios clasificados', icon: ListFilter },
  { id: 'cortes', label: 'Fuentes y cortes', icon: Database },
]

const EXAMPLES = [
  { code: '461110', label: 'Abarrotes' },
  { code: '467111', label: 'Ferreterías' },
]

/** Consulta una ruta GET para un conjunto de parámetros. Cancela solicitudes obsoletas y devuelve datos, carga, error y una función de reintento. */
function useQuery(path, params = {}, enabled = true) {
  const key = JSON.stringify(params)
  const [state, setState] = useState({ data: null, loading: Boolean(enabled), error: '' })
  const [version, setVersion] = useState(0)
  useEffect(() => {
    if (!path || !enabled) {
      setState({ data: null, loading: false, error: '' })
      return
    }
    const controller = new AbortController()
    setState(s => ({ ...s, loading: true, error: '' }))
    apiGet(path, JSON.parse(key), controller.signal)
      .then(data => { if (!controller.signal.aborted) setState({ data, loading: false, error: '' }) })
      .catch(err => { if (!controller.signal.aborted) setState({ data: null, loading: false, error: err.message }) })
    return () => controller.abort()
  }, [path, key, enabled, version])
  return { ...state, retry: () => setVersion(x => x + 1) }
}

/** Presenta la ubicación en el menú, el estado del corte y los controles de navegación. */
function TopBar({ page, estado, onMenu, onReload }) {
  const active = NAV.find(x => x.id === page)
  return <div className="topbar">
    <button className="mobile-menu icon-button" onClick={onMenu} aria-label="Abrir menú"><Menu size={21}/></button>
    <div className="breadcrumbs"><span>Plataforma</span><ChevronRight size={15}/><strong>{active?.label}</strong></div>
    <div className="topbar-right"><span className="online-pill"><span className="status-dot"/>{estado?.corte?.estado === 'publicado' ? 'Corte publicado' : 'Estado por verificar'}</span><button className="icon-button" aria-label="Actualizar datos de pantalla" title="Volver a consultar la API" onClick={onReload}><RefreshCw size={17}/></button><span className="avatar">P</span></div>
  </div>
}

/** Renderiza los módulos visibles y delega la navegación a go. */
function Sidebar({ page, go, opened, close }) {
  return <><div className={`sidebar-backdrop ${opened ? 'visible' : ''}`} onClick={close}/><aside className={`sidebar ${opened ? 'open' : ''}`}>
    <div className="brand"><div className="brand-symbol"><BarChart3 size={25}/></div><div><strong className="brand-name">Segmentacion Comercial</strong></div><button className="icon-button close-menu" onClick={close} aria-label="Cerrar menú"><X size={18}/></button></div>
    <div className="nav-label">ESPACIO DE ANÁLISIS</div>
    <nav className="navigation" aria-label="Navegación principal">{NAV.map(item => <button key={item.id} className={`nav-item ${page === item.id ? 'selected' : ''}`} onClick={() => { go(item.id); close() }}><item.icon size={19}/><span>{item.label}</span>{page === item.id && <span className="nav-pip"/>}</button>)}</nav>
    <div className="sidebar-bottom"><div className="source-box"><div className="source-circle"><Database size={18}/></div><div><strong>Fuente oficial</strong><span>INEGI · DENUE</span></div><ShieldCheck size={17}/></div><p>Datos de establecimientos comerciales del estado de Puebla.</p></div>
  </aside></>
}

/** Resume el corte y la actividad económica del municipio de Puebla. */
function Overview({ estado, cuts, go }) {
  const profile = useQuery('/api/v1/municipios/21114/perfil', { limite: 7, ...(estado?.corte?.id ? { corte_id: estado.corte.id } : {}) }, Boolean(estado?.corte?.id))
  return <>
    <div className="hero"><div className="hero-copy"><div className="hero-kicker"><Activity size={14}/> PLATAFORMA DE INTELIGENCIA COMERCIAL</div><h1>Descubre el potencial comercial de <em>Puebla.</em></h1><p>Explora establecimientos, identifica competencia y compara municipios con información del DENUE y segmentación K-Means.</p><button className="hero-button" onClick={() => go('nichos')}>Explorar oportunidades <ArrowRight size={17}/></button></div><div className="hero-art" aria-hidden="true"><div className="hero-circle one"/><div className="hero-circle two"/><div className="hero-orbit"/><div className="hero-glass"><BarChart3 size={42}/><span className="mini-data"><i/><i/><i/><i/><i/></span></div></div></div>
    <div className="stats-grid">
      <Statistic icon={Warehouse} label="Establecimientos" value={number(estado?.establecimientos)} sub="Registros del corte publicado" tint="mint"/>
      <Statistic icon={MapPinned} label="Municipios" value={number(estado?.municipios)} sub="Cobertura estatal" tint="blue"/>
      <Statistic icon={ListFilter} label="Indicadores" value={number(estado?.indicadores)} sub="Actividades por municipio" tint="gold"/>
    </div>
    <div className="two-column">
      <Panel title="Actividades destacadas en Puebla" subtitle="Municipio de Puebla · establecimientos por clase SCIAN" action={<button className="link-button" onClick={() => go('perfil')}>Ver perfil <ArrowRight size={15}/></button>}>
        {profile.loading ? <Loading/> : profile.error ? <ErrorMessage message={profile.error} onRetry={profile.retry}/> : <ProfileBars activities={profile.data?.actividades || []} limit={7}/>}
      </Panel>
      <Panel title="Tu plataforma en acción" subtitle="Selecciona un módulo para empezar a explorar">
        <div className="quick-actions">{[
          { icon: MapPinned, title: 'Perfil económico', desc: 'Conoce las actividades principales de un municipio', to: 'perfil', color: 'mint' },
          { icon: Search, title: 'Nichos y competencia', desc: 'Encuentra dónde se concentran los giros que te interesan', to: 'nichos', color: 'blue' },
          { icon: GitBranch, title: 'Municipios similares', desc: 'Compara zonas del mismo grupo de K-Means', to: 'similares', color: 'violet' },
          { icon: ListFilter, title: 'Municipios clasificados', desc: 'Consulta los grupos y sus nuevas subdivisiones económicas', to: 'segmentacion', color: 'mint' },
        ].map(x => <button className="quick-row" key={x.to} onClick={() => go(x.to)}><span className={`quick-icon ${x.color}`}><x.icon size={18}/></span><span><strong>{x.title}</strong><small>{x.desc}</small></span><ChevronRight size={17}/></button>)}</div>
      </Panel>
    </div>
    <div className="info-strip"><div className="info-strip-icon"><CircleHelp size={19}/></div><div><strong>La consulta ya funciona; la automatización está pendiente.</strong><span>Esta versión lee resultados almacenados. En la siguiente etapa conectaremos un trabajador para detectar nuevos cortes sin abrir la terminal.</span></div><button className="link-button" onClick={() => go('cortes')}>Ver fuente <ArrowRight size={15}/></button></div>
  </>
}

/** Combina filtros municipales y de corte con el perfil, LQ, mapa y asistente. */
function ProfilePage({ municipalities, cuts }) {
  const [municipio, setMunicipio] = useState('21114')
  const [corte, setCorte] = useState('')
  const [limit, setLimit] = useState('20')
  const query = useQuery(municipio ? `/api/v1/municipios/${municipio}/perfil` : '', { ...(corte && { corte_id: corte }), limite: limit }, !!municipio)
  const data = query.data
  return <>
    <Heading eyebrow="RF-03 · Perfil económico municipal" title="Conoce la actividad de cada municipio" description="Consulta las clases económicas, el número de establecimientos y su peso dentro del municipio."/>
    <Panel title="Selecciona tu municipio" subtitle="Los datos se obtienen del corte seleccionado en PostgreSQL"><div className="filter-grid three"><Field label="Municipio"><MunicipalitySelect municipalities={municipalities} value={municipio} onChange={setMunicipio}/></Field><Field label="Corte disponible"><CutSelect cuts={cuts} value={corte} onChange={setCorte}/></Field><Field label="Número de actividades"><select value={limit} onChange={e => setLimit(e.target.value)}><option value="10">10 actividades</option><option value="20">20 actividades</option><option value="50">50 actividades</option><option value="100">100 actividades</option></select></Field></div></Panel>
    {query.loading ? <Loading/> : query.error ? <ErrorMessage message={query.error} onRetry={query.retry}/> : data && <>
      <div className="inline-metrics"><div><span>Municipio</span><strong>{data.municipio?.nombre}</strong></div><div><span>Establecimientos</span><strong>{number(data.total_establecimientos)}</strong></div><div><span>Periodo consultado</span><strong>{data.corte?.periodo}</strong></div></div>
      <MunicipalSpecializations key={data.municipio.clave + ":" + data.corte.id}
        clave={data.municipio.clave} corte={data.corte.id}/>
      <MunicipalMap key={data.municipio.clave + ":" + data.corte.id} clave={data.municipio.clave} corte={data.corte.id}/>
      <div className="two-column profile-columns"><Panel title="Actividades predominantes" subtitle="Cantidad de establecimientos registrados"><ProfileBars activities={data.actividades || []} limit={10}/></Panel><Panel title="Detalle por clase SCIAN" subtitle="Ordenado por número de establecimientos"><div className="table-scroll"><table className="data-table"><thead><tr><th>Clase / actividad</th><th className="numeric">Cantidad</th><th className="numeric">%</th></tr></thead><tbody>{(data.actividades || []).map(a => <tr key={a.codigo_scian}><td><span className="table-code">{a.codigo_scian}</span><br/>{a.descripcion}</td><td className="numeric bold-number">{number(a.cantidad)}</td><td className="numeric">{pct(a.porcentaje)}</td></tr>)}</tbody></table></div></Panel></div>
      <AsistenteIA key={data.municipio.clave} municipalities={municipalities}
        filtros={{ tipo: 'perfil', municipio: data.municipio.clave, corte_id: data.corte.id, limite: Number(limit) }}/>
    </>}
  </>
}

const formatoLq = new Intl.NumberFormat('es-MX', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

/** Consulta el LQ del mismo corte que el perfil y explica el caso sin subsectores calificados. */
function MunicipalSpecializations({ clave, corte }) {
  const query = useQuery('/api/v1/municipios/' + clave + '/especializaciones', { corte_id: corte })
  const data = query.data
  const criterios = data?.parametros
  const subtitulo = criterios && [
    'Mínimo ' + number(criterios.min_establecimientos) + ' establecimientos',
    pct(criterios.min_porcentaje_municipal) + ' o más del total municipal',
    'LQ de ' + number(criterios.min_lq) + ' o más',
  ].join(' · ')

  return <Panel title="Especializaciones económicas" subtitle={subtitulo}>
    {query.loading ? <Loading text="Consultando especializaciones…"/> :
      query.error ? <ErrorMessage message={query.error} onRetry={query.retry}/> :
      data?.especializaciones.length ? <>
        <div className="table-scroll"><table className="data-table">
          <thead><tr>
            <th scope="col">Subsector SCIAN</th><th scope="col" className="numeric">Establecimientos</th>
            <th scope="col" className="numeric">% municipal</th><th scope="col" className="numeric">% estatal</th>
            <th scope="col" className="numeric" aria-sort="descending">LQ</th>
          </tr></thead>
          <tbody>{data.especializaciones.map(fila => <tr key={fila.subsector}>
            <td><span className="table-code">{fila.subsector}</span><br/>{fila.descripcion}</td>
            <td className="numeric">{number(fila.establecimientos)} de {number(fila.total_establecimientos_municipales)}</td>
            <td className="numeric">{pct(fila.porcentaje_municipal)}</td>
            <td className="numeric">{pct(fila.porcentaje_estatal)}</td>
            <td className="numeric bold-number">{formatoLq.format(fila.lq)}</td>
          </tr>)}</tbody>
        </table></div>
        <p className="small-muted">El LQ indica cuántas veces la participación del subsector en el municipio supera su participación en Puebla.</p>
      </> : <Empty title="Sin especializaciones para este corte"
        description="Ningún subsector del municipio cumple los tres criterios de especialización."/>}
  </Panel>
}

/** Solicita coordenadas para la clave y corte y distingue lista vacía de fallo de lectura. */
function MunicipalMap({ clave, corte }) {
  const query = useQuery(`/api/v1/municipios/${clave}/ubicaciones`, { corte_id: corte })
  const points = query.data?.ubicaciones || []
  return <Panel title="Mapa de establecimientos" subtitle="Ubicaciones aproximadas registradas por INEGI · DENUE">
    {query.loading ? <Loading text="Consultando coordenadas DENUE..."/> :
      query.error ? <ErrorMessage message={query.error} onRetry={query.retry}/> :
      points.length ? <>
        <EstablishmentsMap points={points}/>
        <p className="small-muted">{number(points.length)} ubicaciones mostradas{query.data.hay_mas && ' · El mapa muestra una parte de los registros georreferenciados.'}</p>
      </> : <Empty title="Sin ubicaciones disponibles" description="No hay coordenadas DENUE utilizables para este municipio y corte."/>}
  </Panel>
}

/** Consulta nichos con filtros confirmados. Ordena en el navegador y comparte el orden con la tabla y el CSV. */
function ComparePage({ cuts }) {
  const [selected, setSelected] = useState(['461110'])
  const [orden, setOrden] = useState('cantidad')
  const [cut, setCut] = useState('')
  const [filters, setFilters] = useState({ giros: '461110' })
  const [validation, setValidation] = useState('')
  const q = useQuery('/api/v1/nichos', filters)
  const rows = React.useMemo(() => [...(q.data?.municipios || [])].sort((a, b) =>
    Number(b[orden]) - Number(a[orden]) || a.municipio.localeCompare(b.municipio, 'es-MX')
  ), [q.data, orden])
  function submit(e) {
    e.preventDefault()
    if (!selected.length) { setValidation('Selecciona al menos una actividad económica.'); return }
    setValidation('')
    setFilters({ giros: selected.join(','), ...(cut && { corte_id: cut }) })
  }
  return <>
    <Heading eyebrow="RF-04 · RF-05" title="Nichos y competencia" description="Busca uno o varios giros por nombre y compara su presencia en los 217 municipios."/>
    <Panel title="Configura tu análisis" subtitle="Busca por nombre y agrega varios giros; no necesitas memorizar códigos SCIAN"><form onSubmit={submit} className="filters-form"><div className="filter-grid two"><ActivityPicker label="Actividades o giros económicos" value={selected} onChange={setSelected} multiple/><Field label="Corte disponible"><CutSelect cuts={cuts} value={cut} onChange={setCut}/></Field></div><div className="form-bottom"><div className="examples"><span>Buscar también:</span>{EXAMPLES.map(x => <button type="button" className="chip" key={x.code} onClick={() => setSelected(old => [...new Set([...old, x.code])])}>{x.label}</button>)}</div><button className="primary-button" type="submit"><Search size={17}/> Analizar municipios</button></div>{validation && <div className="form-error">{validation}</div>}</form></Panel>
    <Panel title="Resultados del análisis" subtitle={q.data ? `${number(q.data.municipios?.length)} municipios · ${q.data.giros?.length} giros · ${q.data.corte?.periodo}` : 'Ordenados según los giros seleccionados'} action={<ExportCSV rows={rows} filename="nichos-y-competencia-puebla.csv"/>}>{q.loading ? <Loading/> : q.error ? <ErrorMessage message={q.error} onRetry={q.retry}/> : <><div className="results-order"><Field label="Ordenar resultados"><select value={orden} onChange={e => setOrden(e.target.value)}><option value="cantidad">Cantidad de mayor a menor</option><option value="porcentaje">Porcentaje municipal de mayor a menor</option></select></Field></div><ResultsTable rows={rows} limit={15}/></>}</Panel>
    {!q.loading && !q.error && q.data && <AsistenteIA
      filtros={{ tipo: 'nichos', giros: q.data.giros, orden, corte_id: q.data.corte.id }}/>}
    <p className="footnote">Los establecimientos registrados indican concentración, no necesariamente demanda o rentabilidad.</p>
  </>
}

/** Conserva municipio, giro, nivel y corte de la búsqueda; cambia la clave del resultado para reiniciar la consulta. */
function SimilarPage({ municipalities, cuts }) {
  const [municipio, setMunicipio] = useState('21154')
  const [giro, setGiro] = useState('461110')
  const [nivel, setNivel] = useState('detallado')
  const [cut, setCut] = useState('')
  const [params, setParams] = useState({ municipio: '21154', giro: '461110', nivel: 'detallado' })
  const [validation, setValidation] = useState('')
  const [filtro, setFiltro] = useState('con_actividad')
  const [orden, setOrden] = useState('cantidad')
  function submit(e) { e.preventDefault(); if (!municipio || !giro) { setValidation('Selecciona un municipio y una actividad económica.'); return }; setValidation(''); setParams({ municipio, giro, nivel, cut }) }
  return <>
    <Heading eyebrow="RF-09 · Municipios similares" title="Encuentra mercados parecidos" description="Usa el grupo general o los subgrupos detallados para encontrar municipios con una composición económica semejante, y priorízalos por giro."/>
    <Panel title="Configura la comparación" subtitle="El filtro detallado limita la búsqueda a municipios de un mismo subgrupo"><form onSubmit={submit} className="filters-form"><div className="filter-grid two"><Field label="Municipio de referencia"><MunicipalitySelect municipalities={municipalities} value={municipio} onChange={setMunicipio}/></Field><ActivityPicker label="Actividad económica" value={giro} onChange={setGiro}/><Field label="Nivel de similitud"><select value={nivel} onChange={e => setNivel(e.target.value)}><option value="detallado">Detallado (subgrupo, si existe)</option><option value="general">General (grupo K-Means)</option></select></Field><Field label="Corte disponible"><CutSelect cuts={cuts} value={cut} onChange={setCut}/></Field></div><div className="form-bottom"><span className="filter-note">Puedes filtrar y ordenar los municipios en los resultados.</span><button className="primary-button" type="submit"><Search size={17}/> Buscar similares</button></div>{validation && <div className="form-error">{validation}</div>}</form></Panel>
    <SimilarResults key={JSON.stringify(params)} params={params} municipalities={municipalities}
      filtro={filtro} setFiltro={setFiltro} orden={orden} setOrden={setOrden}/>
  </>
}

const FORMATO_PORCENTAJE_SIMILARES = new Intl.NumberFormat('es-MX', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
})

/** Distingue el universo K-Means de las filas visibles y pasa el mismo filtro al CSV y al asistente. */
function SimilarResults({ params, municipalities, filtro, setFiltro, orden, setOrden }) {
  const q = useQuery('/api/v1/municipios/' + params.municipio + '/similares', {
    giro: params.giro, nivel: params.nivel, ...(params.cut && { corte_id: params.cut }),
  })
  const data = q.data
  const rows = React.useMemo(() => filtrarSimilares(data?.municipios ?? [], filtro, orden), [data, filtro, orden])
  if (q.loading) return <Loading/>
  if (q.error) return <ErrorMessage message={q.error} onRetry={q.retry}/>
  if (!data) return null

  const referencia = data.referencia
  const sourceName = referencia?.nombre ?? municipalities.find(x => x.clave === params.municipio)?.nombre ?? params.municipio
  const nivelAplicado = data.nivel_aplicado === 'detallado' ? 'Subgrupo ' + data.grupo + '.' + data.subgrupo : 'General'
  const descripcionVacia = {
    con_actividad: 'Los municipios comparables no registran establecimientos de este giro.',
    todos: 'El grupo o subgrupo no contiene otros municipios.',
    sin_actividad: 'Todos los municipios comparables registran establecimientos de este giro.',
  }
  return <>
    <div className="inline-metrics similar-metrics">
      <div><span>Municipio de referencia</span><strong>{sourceName}</strong></div>
      <div><span>Grupo general</span><strong>Grupo {data.grupo}</strong></div>
      <div><span>Nivel aplicado</span><strong>{nivelAplicado}</strong></div>
      <div><span>Establecimientos del giro</span><strong>{referencia ? number(referencia.cantidad) : '—'}</strong></div>
      <div><span>Porcentaje municipal del giro</span><strong>{referencia ? FORMATO_PORCENTAJE_SIMILARES.format(referencia.porcentaje) + '%' : '—'}</strong></div>
      <div aria-live="polite"><span>Municipios del mismo grupo</span><strong>{number(data.municipios.length)}</strong>
        <span className="similar-filtered-label">Municipios que cumplen el filtro</span><strong>{number(rows.length)}</strong></div>
    </div>
    {data.nota_nivel && <div className="notice warning"><CircleHelp size={18}/>{data.nota_nivel}</div>}
    <Panel title="Municipios del mismo grupo" subtitle={'Excluye a ' + sourceName}
      action={<ExportCSV rows={rows} filename="municipios-similares.csv"/>}>
      <div className="filter-grid two similar-result-filters">
        <Field label="Filtrar municipios comparables"><select value={filtro} onChange={e => setFiltro(e.target.value)}>
          <option value="con_actividad">Solo municipios con actividad registrada</option>
          <option value="todos">Todos los municipios comparables</option>
          <option value="sin_actividad">Solo municipios sin actividad registrada</option>
        </select></Field>
        <Field label="Ordenar resultados"><select value={orden} onChange={e => setOrden(e.target.value)}>
          <option value="cantidad">Cantidad de mayor a menor</option>
          <option value="porcentaje">Porcentaje municipal de mayor a menor</option>
        </select></Field>
      </div>
      {rows.length ? <ResultsTable rows={rows} limit={15}/> : <Empty title="Sin resultados para el filtro"
        description={descripcionVacia[data.municipios.length ? filtro : 'todos']}/>}
    </Panel>
    <AsistenteIA filtros={{ tipo: 'similares', municipio: data.municipio_referencia, giros: [data.giro],
      nivel: data.nivel_solicitado, corte_id: data.corte.id, filtro_actividad: filtro, orden }}/>
  </>
}

/** Navega por grupos y subgrupos del modelo registrado y filtra sus municipios. */
function SegmentPage({ cuts }) {
  const [cut, setCut] = useState('')
  const [group, setGroup] = useState(null)
  const [subgroup, setSubgroup] = useState('todos')
  const [search, setSearch] = useState('')
  const q = useQuery('/api/v1/segmentacion', cut ? { corte_id: cut } : {})
  const groups = q.data?.grupos || []
  const active = groups.find(x => x.grupo === group) || groups[0]
  const filtered = (active?.municipios || []).filter(m => (subgroup === 'todos' || String(m.subgrupo) === subgroup) && m.nombre.toLocaleLowerCase('es-MX').includes(search.trim().toLocaleLowerCase('es-MX')))
  return <>
    <Heading eyebrow="RF-02 · Segmentación económica" title="Municipios clasificados" description="Explora los grupos generales de K-Means y la segmentación más precisa por subsectores SCIAN. Cada municipio aparece en su grupo correspondiente."/>
    <Panel title="Modelo y corte" subtitle="Los grupos son resultados almacenados en PostgreSQL"><div className="filter-grid two"><Field label="Corte publicado"><CutSelect value={cut} onChange={x => { setCut(x); setGroup(null); setSubgroup('todos') }} cuts={cuts}/></Field><div className="segment-model-info"><span>Calidad del agrupamiento general</span><strong>{q.data?.modelo?.silhouette_score?.toFixed(4) ?? '—'} · k={q.data?.modelo?.numero_clusters ?? '—'}</strong></div></div></Panel>
    {q.loading ? <Loading text="Consultando grupos y subgrupos..."/> : q.error ? <ErrorMessage message={q.error} onRetry={q.retry}/> : <>
      <div className="segment-card-grid">{groups.map(g => <button type="button" key={g.grupo} className={`segment-card ${active?.grupo === g.grupo ? 'active' : ''}`} onClick={() => { setGroup(g.grupo); setSubgroup('todos'); setSearch('') }}>
        <div className="segment-card-head"><span>GRUPO {g.grupo}</span><span className="segment-count">{g.cantidad_municipios} municipios</span></div>
        <strong>{g.nombre}</strong>
        <div className="segment-traits">{g.sectores.slice(0,3).map(s => <span key={s.sector}>{s.nombre} {s.porcentaje_promedio}%</span>)}</div>
        <small>{g.subgrupos.length ? `${g.subgrupos.length} subgrupos detallados` : 'Sin subdivisión detallada'}</small>
      </button>)}</div>
      {active && <Panel title={`Grupo ${active.grupo} · ${active.cantidad_municipios} municipios`} subtitle="Selecciona un subgrupo para ver exactamente qué municipios lo integran">
        {!!active.subgrupos.length && <div className="subgroup-buttons"><button type="button" className={subgroup === 'todos' ? 'active' : ''} onClick={() => setSubgroup('todos')}>Todos · {active.cantidad_municipios}</button>{active.subgrupos.map(s => <button type="button" key={s.subgrupo} className={subgroup === String(s.subgrupo) ? 'active' : ''} onClick={() => setSubgroup(String(s.subgrupo))}>{s.nombre} · {s.cantidad_municipios}</button>)}</div>}
        {subgroup !== 'todos' && active.subgrupos.length > 0 && <div className="segment-traits subtraits">{active.subgrupos.find(s => String(s.subgrupo) === subgroup)?.sectores.slice(0,3).map(s => <span key={s.sector}>{s.nombre} · {s.porcentaje_promedio}%</span>)}</div>}
        <div className="segment-search"><Search size={18}/><input aria-label="Filtrar municipios del grupo" placeholder="Buscar municipio dentro del grupo..." value={search} onChange={e => setSearch(e.target.value)}/><strong>{filtered.length} resultados</strong></div>
        <div className="municipality-grid">{filtered.map(m => <div className="municipality-tile" key={m.clave}><div><strong>{m.nombre}</strong><small>{m.clave}</small></div><span>{m.subgrupo === null ? `Grupo ${m.grupo}` : `${m.grupo}.${m.subgrupo}`}</span></div>)}</div>
        {!filtered.length && <Empty title="Sin municipios para ese filtro" description="Prueba con otro nombre o subgrupo."/>}
        {!active.subgrupos.length && <div className="notice warning"><CircleHelp size={18}/> Este grupo todavía no tiene una subdivisión detallada. Se conserva su clasificación general.</div>}
      </Panel>}
      {q.data && active && <AsistenteIA filtros={{ tipo: 'kmeans', corte_id: q.data.corte.id,
        grupo: active.grupo, ...(subgroup !== 'todos' && { subgrupo: Number(subgroup) }) }}/>}
      <p className="footnote">Los grupos indican semejanza de proporciones económicas, no proximidad geográfica ni rentabilidad de negocios.</p>
    </>}
  </>
}

/** Muestra cortes publicados, fuente y métricas del modelo que entrega la API. */
function CutsPage({ cuts, estado }) {
  return <><Heading eyebrow="RF-01 · RF-06 · RF-08" title="Fuentes, cortes y versiones" description="Consulta qué capturas están publicadas y qué información utiliza el modelo comercial."/><Panel title="Cortes disponibles" subtitle="Solo se muestran capturas publicadas y válidas"><div className="table-scroll"><table className="data-table"><thead><tr><th>Corte</th><th>Periodo</th><th>Revisión</th><th>Estado</th></tr></thead><tbody>{cuts.map(c => <tr key={c.id}><td className="bold-number">#{c.id}</td><td>{c.periodo}</td><td>{c.revision}</td><td><span className="success-tag"><CheckCircle2 size={14}/> Publicado</span></td></tr>)}</tbody></table></div>{!cuts.length && <Empty title="Sin cortes publicados"/>}</Panel><div className="two-column"><Panel title="Datos del modelo actual"><div className="detail-list"><div><span>Identificador</span><strong>{estado?.modelo?.id ?? '—'}</strong></div><div><span>Grupos K-Means</span><strong>{estado?.modelo?.numero_clusters ?? '—'}</strong></div><div><span>Silhouette Score</span><strong>{estado?.modelo?.silhouette_score ?? '—'}</strong></div><div><span>Corte del modelo</span><strong>{estado?.corte?.periodo ?? '—'}</strong></div></div></Panel><Panel title="Estado de la actualización"><div className="notice warning full"><CircleHelp size={20}/><span>La lectura de los datos está operativa. La detección de nuevos cortes y el procesamiento automático al visitar la web aún deben integrarse con el trabajador de EC2.</span></div><p className="small-muted">Una captura de API identificada por fecha no debe confundirse con una edición histórica oficial del DENUE.</p></Panel></div></>
}

/** Inicializa catálogos y estado usando solicitudes paralelas. Gestiona navegación y errores de arranque. */
export default function App() {
  const [page, setPage] = useState('inicio')
  const [opened, setOpened] = useState(false)
  const [reloadKey, setReloadKey] = useState(0)
  const [boot, setBoot] = useState({ estado: null, municipalities: [], cuts: [], loading: true, error: '' })
  useEffect(() => {
    const controller = new AbortController()
    setBoot(s => ({...s, loading: true, error: ''}))
    Promise.allSettled([
      apiGet('/api/v1/estado', {}, controller.signal),
      apiGet('/api/v1/municipios', {}, controller.signal),
      apiGet('/api/v1/cortes', {}, controller.signal),
    ]).then(results => {
      if (controller.signal.aborted) return
      const failures = results.filter(x => x.status === 'rejected')
      setBoot({
        estado: results[0].status === 'fulfilled' ? results[0].value : null,
        municipalities: results[1].status === 'fulfilled' ? results[1].value : [],
        cuts: results[2].status === 'fulfilled' ? results[2].value : [],
        error: failures.length ? 'No fue posible consultar todos los datos de FastAPI. Comprueba que Uvicorn esté activo en el puerto 8000.' : '',
        loading: false,
      })
    })
    return () => controller.abort()
  }, [reloadKey])

  function go(next) { setPage(next); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  return <div className="app-shell">
    <Sidebar page={page} go={go} opened={opened} close={() => setOpened(false)} />
    <div className="main-shell"><TopBar page={page} estado={boot.estado} onMenu={() => setOpened(true)} onReload={() => setReloadKey(k => k + 1)}/>
      <main className="content">
        {boot.error && <div className="global-error"><AlertCircle size={18}/><span>{boot.error}</span><button onClick={() => setReloadKey(k => k + 1)}>Reintentar</button></div>}
        {boot.loading && !boot.estado ? <Loading text="Conectando con FastAPI y PostgreSQL..."/> : <>
          {page === 'inicio' && <Overview estado={boot.estado} cuts={boot.cuts} go={go}/>}
          {page === 'perfil' && <ProfilePage municipalities={boot.municipalities} cuts={boot.cuts}/>}
          {page === 'nichos' && <ComparePage cuts={boot.cuts}/>}
          {page === 'segmentacion' && <SegmentPage cuts={boot.cuts}/>}
          {page === 'similares' && <SimilarPage municipalities={boot.municipalities} cuts={boot.cuts}/>}
          {page === 'cortes' && <CutsPage estado={boot.estado} cuts={boot.cuts}/>}
        </>}
        <footer className="footer"><span>Segmentacion Comercial · Puebla</span><span>Fuente: INEGI / DENUE · Análisis de establecimientos registrados</span></footer>
      </main>
    </div>
  </div>
}
