/** Mapa Leaflet de puntos del DENUE ya autorizados por el backend. Usa OpenStreetMap como fondo cartográfico. */

import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

/** Instancia el mapa con los puntos recibidos, ajusta la vista y libera Leaflet al cambiar la lista o desmontar. */
export default function EstablishmentsMap({ points }) {
  const container = useRef(null)

  useEffect(() => {
    const map = L.map(container.current, { preferCanvas: true, scrollWheelZoom: false })
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map)

    const bounds = L.latLngBounds([])
    for (const point of points) {
      const position = [point.latitud, point.longitud]
      const label = document.createElement('span')
      label.textContent = point.nombre || `DENUE ${point.id_denue}`
      L.circleMarker(position, { radius: 5, color: '#08685a', fillOpacity: 0.75 })
        .bindPopup(label)
        .addTo(map)
      bounds.extend(position)
    }
    map.fitBounds(bounds, { padding: [24, 24], maxZoom: 16 })
    return () => map.remove()
  }, [points])

  return <div ref={container} className="establishments-map" role="region" aria-label="Mapa interactivo de establecimientos DENUE"/>
}
