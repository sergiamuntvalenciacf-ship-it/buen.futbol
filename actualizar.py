import os
import json
import time
import unicodedata
import requests
from datetime import date, datetime, timezone

FD_KEY = os.environ.get("FOOTBALL_DATA_KEY")
AF_KEY = os.environ.get("FOOTBALL_API_KEY")

FD_HEADERS = {"X-Auth-Token": FD_KEY}
FD_URL = "https://api.football-data.org/v4"

AF_HEADERS = {"x-apisports-key": AF_KEY}
AF_URL = "https://v3.football.api-sports.io"
COPAS = {"CDR": "Copa del Rey", "CL": "Champions League", "EL": "Europa League", "UCL": "Conference League"}
FD_STATUS = {
    "FINISHED": "FT", "IN_PLAY": "LIVE", "PAUSED": "HT", "TIMED": "NS",
    "SCHEDULED": "NS", "POSTPONED": "PST", "CANCELED": "CANC",
    "SUSPENDED": "SUSP", "AWARDED": "AWD"
}
FASES = {
    "PRELIMINARY_ROUND":"Previa", "QUALIFICATION":"Clasificación", "PLAYOFF_ROUND":"Playoff",
    "GROUP_STAGE":"Fase de liga o grupos", "LEAGUE_STAGE":"Fase de liga", "REGULAR_SEASON":"Fase de liga",
    "ROUND_1":"Primera ronda", "ROUND_2":"Segunda ronda", "LAST_64":"Treintaidosavos",
    "LAST_32":"Dieciseisavos", "LAST_16":"Octavos", "QUARTER_FINALS":"Cuartos",
    "SEMI_FINALS":"Semifinales", "THIRD_PLACE":"Tercer puesto", "FINAL":"Final"
}
ultimo_fd = 0.0

MAPA_IDS_AF = {
    "real madrid": 541,
    "barcelona": 529,
    "atletico": 530,
    "athletic": 531,
    "valencia": 532,
    "villarreal": 533,
    "sevilla": 536,
    "betis": 543,
    "real sociedad": 548,
    "celta": 538,
    "getafe": 546,
    "osasuna": 727,
    "mallorca": 798,
    "rayo": 728,
    "girona": 547,
    "alaves": 542,
    "espanyol": 540,
    "las palmas": 534,
    "leganes": 537,
    "valladolid": 720,
    "elche": 797,
    "levante": 539,
    "oviedo": 718
}

def limpiar(texto):
    if not texto:
        return ""
    s = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")

def buscar_id_af(nombre_club):
    s = limpiar(nombre_club)
    for clave, af_id in MAPA_IDS_AF.items():
        if clave in s:
            return af_id
    return None

def pedir_fd(endpoint):
    global ultimo_fd
    if not FD_KEY:
        return {}
    time.sleep(max(0, 6.25 - (time.monotonic() - ultimo_fd)))
    ultimo_fd = time.monotonic()
    try:
        r = requests.get(f"{FD_URL}/{endpoint}", headers=FD_HEADERS, timeout=20)
        if r.status_code == 200:
            return r.json()
        print(f"Aviso FD {endpoint}: HTTP {r.status_code}")
        return {}
    except Exception as e:
        print(f"Error FD {endpoint}: {e}")
        return {}

def pedir_af(endpoint, params=None):
    if not AF_KEY:
        return {}
    try:
        r = requests.get(f"{AF_URL}/{endpoint}", headers=AF_HEADERS, params=params, timeout=20)
        if r.status_code == 200:
            datos = r.json()
            return {} if datos.get("errors") else datos
        print(f"Aviso AF {endpoint}: HTTP {r.status_code}")
        return {}
    except Exception as e:
        print(f"Error AF {endpoint}: {e}")
        return {}

def descargar_stats_jugadores_af(af_team_id, temporada_af):
    jugadores_af = []
    for pagina in [1, 2]:
        resp = pedir_af("players", {"team": af_team_id, "season": temporada_af, "page": pagina})
        for item in resp.get("response") or []:
            p = item.get("player", {})
            stats = item.get("statistics") or []
            jugadores_af.append({
                "id_af": p.get("id"),
                "nombre": p.get("name", ""),
                "nombre_completo": " ".join(filter(None, [p.get("firstname"), p.get("lastname")])),
                "apellido": p.get("lastname", ""),
                "foto": p.get("photo", ""),
                "edad": p.get("age"),
                "stats": stats
            })
        total_p = resp.get("paging", {}).get("total", 1)
        if pagina >= total_p:
            break
        time.sleep(0.6)
    return jugadores_af

def emparejar_jugador(nombre_fd, lista_af):
    objetivo = limpiar(nombre_fd).strip()
    exactos = [j for j in lista_af if objetivo and objetivo in {
        limpiar(j.get("nombre")).strip(), limpiar(j.get("nombre_completo")).strip()
    }]
    return exactos[0] if len(exactos) == 1 else None


def normalizar_partido(m, codigo, nombre):
    estado = FD_STATUS.get(m.get("status"), "TBD")
    marcador = m.get("score") or {}
    final = marcador.get("fullTime") or {}
    descanso = marcador.get("halfTime") or {}
    minuto = m.get("minute")
    jornada = m.get("matchday")
    fase = m.get("stage")
    redonda = f"Regular Season - {jornada}" if codigo == "PD" and jornada else FASES.get(fase, "Partidos")
    if redonda.startswith("Fase de") and jornada:
        redonda += f" · J{jornada}"
    def equipo(t):
        t = t or {}
        return {"id": t.get("id"), "name": t.get("shortName") or t.get("name") or "Por determinar", "logo": t.get("crest")}
    return {
        "fixture": {"id": m.get("id"), "date": m.get("utcDate"),
                    "hora_confirmada": m.get("status") not in {"SCHEDULED", None},
                    "arbitro": next((ref.get("name") for ref in m.get("referees") or [] if ref.get("type") == "REFEREE"), None),
                    "status": {"short": estado, "elapsed": minuto, "minuto_confirmado": isinstance(minuto, int)}},
        "league": {"id": (m.get("competition") or {}).get("id"), "code": codigo,
                   "name": nombre, "matchday": jornada, "round": redonda},
        "teams": {"home": equipo(m.get("homeTeam")), "away": equipo(m.get("awayTeam"))},
        "goals": {"home": final.get("home"), "away": final.get("away")},
        "halftime": {"home": descanso.get("home"), "away": descanso.get("away")}
    }


def actualizar_copas(previas, temporada, ahora):
    resultado = {}
    for codigo, nombre in COPAS.items():
        anterior = previas.get(codigo) or {}
        if anterior.get("temporada") != temporada:
            anterior = {}
        datos = pedir_fd(f"competitions/{codigo}/matches?season={temporada}")
        partidos = [normalizar_partido(m, codigo, nombre) for m in datos.get("matches") or [] if isinstance(m.get("id"), int)]
        resultado[codigo] = {
            "nombre": nombre, "temporada": temporada,
            "estado": "actualizado" if partidos else ("copia" if anterior.get("partidos") else "sin_datos"),
            "actualizado": ahora if partidos else anterior.get("actualizado"),
            "partidos": partidos or anterior.get("partidos", [])
        }
    return resultado


def elegir_equipos(equipos, clubes, temporada, limite=3):
    return sorted(equipos, key=lambda eq: (
        bool(clubes.get(str(eq["id"]), {}).get("plantilla")),
        clubes.get(str(eq["id"]), {}).get("temporada") == temporada,
        clubes.get(str(eq["id"]), {}).get("ultimo_intento", "")
    ))[:limite]


def fecha_intento_antigua(texto, ahora):
    try:
        instante = datetime.strptime(texto, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
        return (ahora - instante).total_seconds() >= 86400
    except (ValueError, TypeError):
        return True


def main():
    datos_previos = {}
    if os.path.exists("datos.json"):
        try:
            with open("datos.json", "r", encoding="utf-8") as f:
                datos_previos = json.load(f)
        except Exception:
            datos_previos = {}

    if not FD_KEY:
        raise SystemExit("Falta configurar FOOTBALL_DATA_KEY. Se conserva datos.json.")
    instante = datetime.now(timezone.utc)
    ahora = instante.strftime("%Y-%m-%d %H:%M UTC")
    # 1. Clasificación y jornada actual oficial
    resp_clasif = pedir_fd("competitions/PD/standings")
    season_info = resp_clasif.get("season", {})
    temporada = int(season_info["startDate"][:4]) if season_info.get("startDate") else datos_previos.get("temporada")
    if not temporada:
        raise SystemExit("No se pudo identificar la temporada. Se conserva datos.json.")
    if datos_previos.get("temporada") != temporada:
        datos_previos = {}
    jornada_actual = season_info.get("currentMatchday") or datos_previos.get("jornada_actual")

    tabla_raw = []
    for st in resp_clasif.get("standings", []):
        if st.get("type") == "TOTAL":
            tabla_raw = st.get("table", [])
            break

    clasificacion = []
    for row in tabla_raw:
        t = row.get("team", {})
        clasificacion.append({
            "rank": row.get("position"),
            "points": row.get("points"),
            "goalsDiff": row.get("goalDifference"),
            "form": row.get("form") or "",
            "team": {
                "id": t.get("id"),
                "name": t.get("shortName") or t.get("name"),
                "fullName": t.get("name"),
                "logo": t.get("crest")
            },
            "all": {
                "played": row.get("playedGames"),
                "win": row.get("won"),
                "draw": row.get("draw"),
                "lose": row.get("lost"),
                "goals": {
                    "for": row.get("goalsFor"),
                    "against": row.get("goalsAgainst")
                }
            }
        })

    if not clasificacion:
        clasificacion = datos_previos.get("clasificacion", [])

    # 2. Calendarios de Liga, Copa y Europa, sin inventar minutos de juego.
    resp_partidos = pedir_fd(f"competitions/PD/matches?season={temporada}")
    partidos_nuevos = [normalizar_partido(m, "PD", "Primera División")
                      for m in resp_partidos.get("matches") or [] if isinstance(m.get("id"), int)]
    if not clasificacion and not partidos_nuevos:
        raise SystemExit("La fuente no devolvió clasificación ni calendario. Se conserva datos.json.")
    partidos = partidos_nuevos or datos_previos.get("partidos", [])
    competiciones = actualizar_copas(datos_previos.get("competiciones", {}), temporada, ahora)

    # 3. Goleadores y asistentes
    resp_scorers = pedir_fd("competitions/PD/scorers?limit=30")
    goleadores_liga = []
    for sc in resp_scorers.get("scorers", []):
        pl = sc.get("player", {})
        tm = sc.get("team", {})
        goleadores_liga.append({
            "id": pl.get("id"),
            "nombre": pl.get("name"),
            "club": tm.get("shortName") or tm.get("name"),
            "clubId": tm.get("id"),
            "escudo": tm.get("crest"),
            "partidos": sc.get("playedMatches") or 0,
            "goles": sc.get("goals") or 0,
            "asistencias": sc.get("assists") or 0,
            "penaltis": sc.get("penalties") or 0
        })

    if not goleadores_liga:
        goleadores_liga = datos_previos.get("goleadores", [])
    goleadores_por_id = {j["id"]: j for j in goleadores_liga if j.get("id") is not None}
    clubes_info = datos_previos.get("clubes", {})
    equipos_lista = [f["team"] for f in clasificacion if f["team"].get("id") is not None]
    pendientes = elegir_equipos(equipos_lista, clubes_info, temporada)
    for eq in pendientes:
        eq_id = str(eq["id"])
        anterior = clubes_info.get(eq_id, {})
        detalle = pedir_fd(f"teams/{eq_id}")
        plantilla = detalle.get("squad") or []
        if not plantilla:
            clubes_info[eq_id] = {**anterior, "ultimo_intento": ahora}
            continue

        af_id = buscar_id_af(eq.get("fullName") or eq.get("name"))
        intentar_af = AF_KEY and af_id and fecha_intento_antigua(anterior.get("intento_stats"), instante)
        lista_af = descargar_stats_jugadores_af(af_id, temporada) if intentar_af else []
        # Un fallo del proveedor no elimina estadísticas de esta temporada ya comprobadas.
        existentes = {
            j.get("id"): j for j in anterior.get("plantilla", [])
            if j.get("temporada_stats") == temporada and j.get("fuente_stats") == "api-football"
        }
        jugadores = []
        for j in plantilla:
            if not isinstance(j.get("id"), int):
                continue
            match = emparejar_jugador(j.get("name"), lista_af)
            cache = existentes.get(j["id"]) or {}
            stats_comp = []
            if match:
                for st in match.get("stats") or []:
                    liga = st.get("league") or {}
                    if liga.get("season") != temporada or (st.get("team") or {}).get("id") != af_id:
                        continue
                    juegos, goles, tarjetas = (st.get(k) or {} for k in ("games", "goals", "cards"))
                    stats_comp.append({
                        "competicion": liga.get("name") or "Competición",
                        "posicion": juegos.get("position") or j.get("position"),
                        "apariciones": juegos.get("appearences"), "titularidades": juegos.get("lineups"),
                        "minutos": juegos.get("minutes"), "goles": goles.get("total"),
                        "asistencias": goles.get("assists"), "amarillas": tarjetas.get("yellow"),
                        "rojas": tarjetas.get("red"), "valoracion": juegos.get("rating")
                    })
            candidata = goleadores_por_id.get(j["id"])
            fuente = "api-football" if stats_comp else cache.get("fuente_stats")
            if not stats_comp:
                stats_comp = cache.get("estadisticas_competiciones") or []
            if not stats_comp and candidata and candidata.get("clubId") == eq["id"]:
                fuente = "goleadores-liga"
                stats_comp = [{
                    "competicion": "Primera División", "posicion": j.get("position"),
                    "apariciones": candidata.get("partidos"), "goles": candidata.get("goles"),
                    "asistencias": candidata.get("asistencias")
                }]
            try:
                nac = date.fromisoformat(j.get("dateOfBirth"))
                edad = instante.year - nac.year - ((instante.month, instante.day) < (nac.month, nac.day))
            except (TypeError, ValueError):
                edad = None
            jugadores.append({
                "id": j["id"], "nombre": j.get("name"), "edad": edad, "posicion": j.get("position"),
                "nacionalidad": j.get("nationality"), "foto": (match or {}).get("foto") or cache.get("foto"),
                "temporada_stats": temporada, "fuente_stats": fuente,
                "estadisticas_competiciones": stats_comp
            })
        if jugadores:
            clubes_info[eq_id] = {
                "id": eq["id"], "nombre": eq["name"], "escudo": eq["logo"],
                "estadio": detalle.get("venue"), "entrenador": (detalle.get("coach") or {}).get("name"),
                "temporada": temporada, "ultimo_intento": ahora, "actualizado": ahora,
                "intento_stats": ahora if intentar_af else anterior.get("intento_stats"),
                "tiene_stats_detalladas": any(j["fuente_stats"] == "api-football" for j in jugadores),
                "plantilla": jugadores
            }
        else:
            clubes_info[eq_id] = {**anterior, "ultimo_intento": ahora}

    resultado = {
        "marca": "buen.futbol",
        "ultima_actualizacion": ahora,
        "temporada": temporada,
        "jornada_actual": jornada_actual,
        "liga_actualizada": ahora if partidos_nuevos else datos_previos.get("liga_actualizada", datos_previos.get("ultima_actualizacion")),
        "competiciones": competiciones,
        "liga": {
            "nombre": "Primera División",
            "logo": "https://upload.wikimedia.org/wikipedia/commons/thumb/0/0f/LaLiga_logo_2023.svg/512px-LaLiga_logo_2023.svg.png"
        },
        "clasificacion": clasificacion,
        "partidos": partidos,
        "goleadores": goleadores_liga,
        "clubes": clubes_info
    }

    with open("datos.json.tmp", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
    os.replace("datos.json.tmp", "datos.json")

    print(f"buen.futbol actualizado ({ahora}). Jornada actual: {jornada_actual}. Clubes cargados: {len(clubes_info)}/20.")

if __name__ == "__main__":
    main()
