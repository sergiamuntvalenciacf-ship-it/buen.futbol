# buen.futbol
Web estática de resultados, clasificaciones y plantillas. Conserva el HTML original y
genera `datos.json` desde el flujo existente de GitHub Actions.

- LaLiga usa football-data.org. Copa del Rey, Champions, Europa League y Conference consultan sus propios calendarios. El acceso varía según la cobertura de la cuenta. Si no hay datos, la web lo indica; nunca genera resultados. Los octavos de Copa 2026/27 tienen un respaldo editorial con fuentes.
- Las plantillas se actualizan por lotes de tres, dando prioridad a clubes sin plantilla. Cuando la API opcional no devuelve estadísticas de la temporada, se muestran los datos disponibles del ranking liguero o «—», no cero. No se combinan temporadas.
- Para desarrollo: `python3 -m http.server 8000`. Pruebas sin servicios externos:
  `python3 -m unittest discover -s tests -v` (requiere el mismo paquete `requests` que el actualizador) y `node tests/pantalla.cjs`.
- El actualizador usa los secretos de GitHub ya configurados (`FOOTBALL_DATA_KEY` y, opcionalmente, `FOOTBALL_API_KEY`); no deben ir en el repositorio ni en el sitio.
