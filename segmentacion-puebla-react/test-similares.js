/** Pruebas Node con filas sintéticas. Comprueba filtros de actividad, prioridad de orden y exclusión de filas del CSV. */

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { filtrarSimilares } from './src/similares.js'
import { resultadosCSV } from './src/resultadosCSV.js'

const municipios = [
  { municipio: 'Mayor cantidad', cantidad: 20, porcentaje: 2 },
  { municipio: 'Mayor porcentaje', cantidad: 5, porcentaje: 10 },
  { municipio: 'Sin registros', cantidad: 0, porcentaje: 0 },
]
const nombres = filas => filas.map(fila => fila.municipio)

test('filtra las tres vistas y conserva el universo original', () => {
  assert.deepEqual(nombres(filtrarSimilares(municipios, 'con_actividad', 'cantidad')), nombres(municipios.slice(0, 2)))
  assert.deepEqual(filtrarSimilares(municipios, 'todos', 'cantidad'), municipios)
  assert.deepEqual(filtrarSimilares(municipios, 'sin_actividad', 'cantidad'), municipios.slice(2))
  assert.equal(municipios.length, 3)
  assert.deepEqual(filtrarSimilares(municipios.slice(2), 'con_actividad', 'cantidad'), [])
})

test('ordena por porcentaje y usa solamente las filas visibles para exportar', () => {
  const filas = filtrarSimilares(municipios, 'con_actividad', 'porcentaje')
  assert.deepEqual(nombres(filas), ['Mayor porcentaje', 'Mayor cantidad'])
  assert.equal(resultadosCSV(filas), 'municipio,cantidad,porcentaje\r\n"Mayor porcentaje","5","10"\r\n"Mayor cantidad","20","2"')
  assert.equal(resultadosCSV([]), '')
})

test('el filtro se aplica a la nueva respuesta al cambiar la búsqueda', () => {
  const nuevaConsulta = [{ municipio: 'Otro comparable', cantidad: 0, porcentaje: 0 }]
  assert.deepEqual(filtrarSimilares(nuevaConsulta, 'sin_actividad', 'cantidad'), nuevaConsulta)
  assert.deepEqual(filtrarSimilares(nuevaConsulta, 'con_actividad', 'cantidad'), [])
})
