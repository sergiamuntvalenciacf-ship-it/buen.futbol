import os
import json
import time
import unicodedata
import requests
from datetime import datetime, timezone

FD_KEY = os.environ.get("FOOTBALL_DATA_KEY")
AF_KEY = os.environ.get("FOOTBALL_API_KEY")

FD_HEADERS = {"X-Auth-Token": FD_KEY}
FD_URL = "https://api.football-data.org/v4"

AF_HEADERS = {"x-apisports-key": AF_KEY}
AF_URL = "https://v3.football.api-sports.io"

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
            return r.json()
        print(f"Aviso AF {endpoint}: HTTP {r.status_code}")
        return {}
    except Exception as e:
        print(f"Error AF {endpoint}: {e}")
        return {}

def descargar_stats_jugadores_af(af_team_id, temporada_af=2024):
    jugadores_af = []
    for pagina in [1, 2]:
        resp = pedir_af("players", {"team": af_team_id, "season": temporada_af, "page": pagina})
        for item in resp.get("response") or []:
            p = item.get("player", {})
            stats = item.get("statistics") or []
            jugadores_af.append({
                "id_af": p.get("id"),
                "nombre": p.get("name", ""),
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
    if not lista_af:
        return None
    norm_fd = limpiar(nombre_fd)
    palabras = [p for p in norm_fd.split() if len(p) > 2]
    apellido = palabras[-1] if palabras else norm_fd

    for j in lista_af:
        if limpiar(j["nombre"]) == norm_fd:
            return j
    for j in lista_af:
        if apellido and apellido in limpiar(j["apellido"]):
            return j
    for j in lista_af:
        if apellido and apellido in limpiar(j["nombre"]):
            return j
    return None

def main():
    datos_previos = {}
    if os.path.exists("datos.json"):
        try:
            with open("datos.json", "r", encoding="utf-8") as f:
                datos_previos = json.load(f)
        except Exception:
            datos_previos = {}

    # 1. Clasificación y jornada actual oficial
    resp_clasif = pedir_fd("competitions/PD/standings")
    season_info = resp_clasif.get("season", {})
    temporada = int(season_info.get("startDate", "2026")[:4]) if season_info.get("startDate") else 2026
    jornada_actual = season_info.get("currentMatchday")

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

    # 2. Todos los partidos de Primera División con detalles de descanso y árbitro
    time.sleep(6.5)
    resp_partidos = pedir_fd("competitions/PD/matches")
    matches_raw = resp_partidos.get("matches", [])

    mapa_estado = {
        "FINISHED": "FT",
        "IN_PLAY": "LIVE",
        "PAUSED": "HT",
        "TIMED": "NS",
        "SCHEDULED": "NS",
        "POSTPONED": "PST",
        "CANCELED": "CANC"
    }

    partidos = []
    for m in matches_raw:
        st_fd = m.get("status", "SCHEDULED")
        st_short = mapa_estado.get(st_fd, "NS")
        score_ft = m.get("score", {}).get("fullTime", {})
        score_ht = m.get("score", {}).get("halfTime", {})
        home = m.get("homeTeam", {})
        away = m.get("awayTeam", {})
        jornada = m.get("matchday")
        arbitros = [ref.get("name") for ref in (m.get("referees") or []) if ref.get("type") == "REFEREE"]

        minuto = m.get("minute")
        if minuto is None:
            minuto = 90 if st_short == "FT" else (45 if st_short == "HT" else (55 if st_short == "LIVE" else 0))

        partidos.append({
            "fixture": {
                "id": m.get("id"),
                "date": m.get("utcDate"),
                "arbitro": arbitros[0] if arbitros else "",
                "status": {
                    "short": st_short,
                    "elapsed": minuto
                }
            },
            "league": {
                "id": 140,
                "name": "Primera División",
                "matchday": jornada,
                "round": f"Regular Season - {jornada}" if jornada else "Liga"
            },
            "teams": {
                "home": {"id": home.get("id"), "name": home.get("shortName") or home.get("name"), "logo": home.get("crest")},
                "away": {"id": away.get("id"), "name": away.get("shortName") or away.get("name"), "logo": away.get("crest")}
            },
            "goals": {"home": score_ft.get("home"), "away": score_ft.get("away")},
            "halftime": {"home": score_ht.get("home"), "away": score_ht.get("away")}
        })

    if not partidos:
        partidos = datos_previos.get("partidos", [])

    # 3. Goleadores y asistentes
    time.sleep(6.5)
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

    # 4. Plantillas + fotos + estadísticas (3 clubes por ciclo para nunca exceder 10 req/min)
    clubes_info = datos_previos.get("clubes", {})
    equipos_lista = [f["team"] for f in clasificacion]

    pendientes = [
        eq for eq in equipos_lista
        if str(eq["id"]) not in clubes_info
        or not clubes_info[str(eq["id"])].get("tiene_stats_detalladas")
    ]
    if not pendientes and equipos_lista:
        ordenados = sorted(
            equipos_lista,
            key=lambda eq: clubes_info.get(str(eq["id"]), {}).get("actualizado", "")
        )
        pendientes = ordenados[:3]
    else:
        pendientes = pendientes[:3]

    temporada_af = 2024

    for eq in pendientes:
        eq_id = str(eq["id"])
        time.sleep(6.5)
        detalle_eq = pedir_fd(f"teams/{eq_id}")
        squad_raw = detalle_eq.get("squad", [])

        # Filtrar todos los partidos de este club desde la lista ya descargada (sin gastar peticiones extra)
        partidos_club = [
            p for p in partidos
            if str(p["teams"]["home"]["id"]) == eq_id or str(p["teams"]["away"]["id"]) == eq_id
        ]

        af_id = buscar_id_af(eq.get("fullName") or eq.get("name"))
        lista_jug_af = descargar_stats_jugadores_af(af_id, temporada_af) if af_id else []

        jugadores = []
        for j in squad_raw:
            nac = j.get("dateOfBirth")
            edad = None
            if nac:
                try:
                    edad = temporada - int(nac[:4])
                except Exception:
                    edad = None

            match_jug = emparejar_jugador(j.get("name", ""), lista_jug_af)
            foto_url = match_jug.get("foto", "") if match_jug else ""
            if not foto_url and match_jug and match_jug.get("id_af"):
                foto_url = f"https://media.api-sports.io/football/players/{match_jug['id_af']}.png"

            stats_comp = []
            if match_jug and match_jug.get("stats"):
                for st in match_jug["stats"]:
                    mins = st.get("games", {}).get("minutes") or 0
                    ap = st.get("games", {}).get("appearences") or 0
                    tit = st.get("games", {}).get("lineups") or 0
                    gol = st.get("goals", {}).get("total") or 0
                    asis = st.get("goals", {}).get("assists") or 0
                    amar = st.get("cards", {}).get("yellow") or 0
                    roja = st.get("cards", {}).get("red") or 0
                    nota = st.get("games", {}).get("rating")
                    stats_comp.append({
                        "competicion": st.get("league", {}).get("name") or "Primera División",
                        "posicion": st.get("games", {}).get("position") or j.get("position") or "-",
                        "apariciones": ap,
                        "titularidades": tit,
                        "minutos": mins,
                        "goles": gol,
                        "asistencias": asis,
                        "amarillas": amar,
                        "rojas": roja,
                        "valoracion": nota
                    })

            if not stats_comp:
                sc_actual = next((s for s in goleadores_liga if s["id"] == j.get("id")), None)
                stats_comp.append({
                    "competicion": "Primera División",
                    "posicion": j.get("position") or "-",
                    "apariciones": sc_actual["partidos"] if sc_actual else 0,
                    "titularidades": 0,
                    "minutos": 0,
                    "goles": sc_actual["goles"] if sc_actual else 0,
                    "asistencias": sc_actual["asistencias"] if sc_actual else 0,
                    "amarillas": 0,
                    "rojas": 0,
                    "valoracion": None
                })

            jugadores.append({
                "id": j.get("id"),
                "nombre": j.get("name"),
                "edad": edad or (match_jug.get("edad") if match_jug else None),
                "nacionalidad": j.get("nationality") or "",
                "foto": foto_url,
                "temporada_stats": temporada_af if match_jug else temporada,
                "estadisticas_competiciones": stats_comp
            })

        clubes_info[eq_id] = {
            "id": eq["id"],
            "nombre": eq["name"],
            "escudo": eq["logo"],
            "estadio": detalle_eq.get("venue") or "",
            "entrenador": detalle_eq.get("coach", {}).get("name") or "",
            "tiene_stats_detalladas": bool(lista_jug_af),
            "actualizado": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "partidos_todas_competiciones": partidos_club,
            "plantilla": jugadores
        }

    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    resultado = {
        "marca": "buen.futbol",
        "ultima_actualizacion": ahora,
        "temporada": temporada,
        "jornada_actual": jornada_actual,
        "liga": {
            "nombre": "Primera División",
            "logo": "https://upload.wikimedia.org/wikipedia/commons/thumb/0/0f/LaLiga_logo_2023.svg/512px-LaLiga_logo_2023.svg.png"
        },
        "clasificacion": clasificacion,
        "partidos": partidos,
        "goleadores": goleadores_liga,
        "clubes": clubes_info
    }

    with open("datos.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)

    print(f"buen.futbol actualizado ({ahora}). Jornada actual: {jornada_actual}. Clubes cargados: {len(clubes_info)}/20.")

if __name__ == "__main__":
    main()
