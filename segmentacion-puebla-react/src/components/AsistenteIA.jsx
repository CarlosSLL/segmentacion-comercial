/** Panel de inteligencia comercial. Adapta el módulo y sus filtros para el backend; React solo presenta la respuesta estructurada. */

import { useEffect, useRef, useState } from 'react'
import { Sparkles } from 'lucide-react'
import { apiPost } from '../api.js'
import { ErrorMessage, Field, Loading, MunicipalitySelect, Panel } from './Widgets.jsx'

const SECCIONES = [
  ['hallazgos', 'Hallazgos'],
  ['oportunidades', 'Oportunidades para investigar'],
  ['riesgos', 'Riesgos'],
  ['recomendaciones', 'Cómo validar'],
  ['limitaciones', 'Limitaciones'],
]

/** Añade opciones de comparación y enfoque y reinicia el formulario cuando cambia el contexto. */
export default function AsistenteIA({ filtros, municipalities = [] }) {
  const [destino, setDestino] = useState('')
  const [enfoque, setEnfoque] = useState('nichos')
  const consulta = filtros.tipo === 'perfil' && destino && destino !== filtros.municipio
    ? { ...filtros, tipo: 'comparacion', municipio_comparar: destino }
    : filtros.tipo === 'nichos' ? { ...filtros, tipo: enfoque } : filtros

  return <Panel title="Asistente de inteligencia comercial">
    {filtros.tipo === 'perfil' && municipalities.length > 1 &&
      <div className="assistant-filter"><Field label="Comparar con otro municipio (opcional)">
        <MunicipalitySelect municipalities={municipalities.filter(m => m.clave !== filtros.municipio)}
          id="asistente-municipio" value={destino} onChange={setDestino}/>
      </Field></div>}
    {filtros.tipo === 'nichos' &&
      <div className="assistant-filter"><Field label="Enfoque de la interpretación">
        <select value={enfoque} onChange={e => setEnfoque(e.target.value)}>
          <option value="nichos">Nichos comerciales</option>
          <option value="competencia">Competencia comercial</option>
        </select>
      </Field></div>}
    <ConsultaIA key={JSON.stringify(consulta)} filtros={consulta}/>
  </Panel>
}

/** Gestiona pregunta, carga y resultado; cancela la solicitud previa al cambiar el contexto. */
function ConsultaIA({ filtros }) {
  const [abierto, setAbierto] = useState(false)
  const [pregunta, setPregunta] = useState('')
  const [estado, setEstado] = useState({ cargando: false, error: '', analisis: null })
  const pendiente = useRef(null)
  useEffect(() => () => pendiente.current?.abort(), [])

  /** Elige interpretar o preguntar, envía los filtros y solo presenta el último resultado vigente. */
  async function consultar(texto) {
    pendiente.current?.abort()
    const controller = new AbortController()
    pendiente.current = controller
    setAbierto(true)
    setEstado({ cargando: true, error: '', analisis: null })
    try {
      const ruta = texto ? 'preguntar' : 'interpretar'
      const body = texto ? { ...filtros, pregunta: texto } : filtros
      const analisis = await apiPost(`/api/v1/ia/${ruta}`, body, controller.signal)
      if (!controller.signal.aborted) setEstado({ cargando: false, error: '', analisis })
    } catch (error) {
      if (!controller.signal.aborted) setEstado({ cargando: false, error: error.message, analisis: null })
    }
  }

  return <div className="assistant">
    <button type="button" className="primary-button" disabled={estado.cargando} onClick={() => consultar()}>
      <Sparkles size={16} aria-hidden="true"/> Interpretar con IA
    </button>
    {abierto && <form className="assistant-question" onSubmit={e => { e.preventDefault(); consultar(pregunta.trim()) }}>
      <Field label="Pregunta sobre estos datos" hint="Evita compartir datos personales o de contacto.">
        <textarea value={pregunta} onChange={e => setPregunta(e.target.value)} minLength={5} maxLength={500}
          rows={2} required placeholder="¿Qué diferencia hay en la participación de este giro?"/>
      </Field>
      <button className="secondary-button" disabled={estado.cargando || pregunta.trim().length < 5}>Preguntar</button>
    </form>}
    <div aria-live="polite" aria-busy={estado.cargando}>
      {estado.cargando && <Loading text="Analizando los datos del corte…"/>}
      {estado.error && <ErrorMessage message={estado.error}/>}
      {estado.analisis && <Respuesta analisis={estado.analisis}/>}
    </div>
  </div>
}

/** Presenta evidencias verificadas por FastAPI, limitaciones y procedencia, como texto React. */
function Respuesta({ analisis }) {
  return <div className="assistant-answer">
    <p className="small-muted">Fuente INEGI · DENUE | Corte #{analisis.corte_id} · {analisis.periodo}</p>
    <p>{analisis.resumen}</p>
    {SECCIONES.map(([campo, titulo]) => analisis[campo].length > 0 && <section key={campo}>
      <h3>{titulo}</h3>
      <ul>{analisis[campo].map((texto, i) => <li key={i}>{texto}</li>)}</ul>
    </section>)}
    {analisis.datos_utilizados.length > 0 && <section>
      <h3>Datos utilizados</h3>
      <dl>{analisis.datos_utilizados.map(dato => <div key={dato.id}>
        <dt>{dato.indicador}</dt><dd>{dato.valor}</dd>
      </div>)}</dl>
    </section>}
  </div>
}
