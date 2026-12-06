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

def normalizar(texto):
    if not texto:
        return ""
    s = unicodedata.normalize("NFD", texto.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    for palabra in ["cf", "fc", "cd", "ud", "rcd", "rc", "ca", "sad", "de", "real", "club", "balompie", "atletico"]:
        s = s.replace(f" {palabra} ", " ").replace(f"{palabra} ", "").replace(f" {palabra}", "")
    return "".join(c for c in s if c.isalnum())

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

def obtener_temporada_af():
    resp = pedir_af("leagues", {"id": 140})
    seasons = resp.get("response", [{}])[0].get("seasons", [])
    # Buscar la temporada más reciente con cobertura de estadísticas de jugadores
    validas = [s["year"] for s in seasons if s.get("coverage", {}).get("players")]
    if validas:
        return max(validas)
    return 2024

def mapear_equipos_af(temporada_af):
    resp = pedir_af("teams", {"league": 140, "season": temporada_af})
    mapa = {}
    for item in resp.get("response", []):
        t = item.get("team", {})
        clave = normalizar(t.get("name", ""))
        if clave:
            mapa[clave] = {"id": t.get("id"), "name": t.get("name"), "logo": t.get("logo")}
    return mapa

def descargar_stats_jugadores_af(af_team_id, temporada_af):
    jugadores_af = []
    for pagina in [1, 2]:
        resp = pedir_af("players", {"team": af_team_id, "season": temporada_af, "page": pagina})
        for item in resp.get("response", []):
            p = item.get("player", {})
            stats = item.get("statistics", [])
            jugadores_af.append({
                "nombre": p.get("name", ""),
                "apellido": p.get("lastname", ""),
                "foto": p.get("photo", ""),
                "edad": p.get("age"),
                "stats": stats
            })
        total_p = resp.get("paging", {}).get("total", 1)
        if pagina >= total_p:
            break
        time.sleep(0.8)
    return jugadores_af

def emparejar_jugador(nombre_fd, lista_af):
    if not lista_af:
        return None
    norm_fd = normalizar(nombre_fd)
    partes_fd = [normalizar(x) for x in nombre_fd.split() if len(x) > 2]
    apellido_fd = partes_fd[-1] if partes_fd else norm_fd

    for j in lista_af:
        if normalizar(j["nombre"]) == norm_fd:
            return j
    for j in lista_af:
        if apellido_fd and apellido_fd == normalizar(j["apellido"]):
            return j
    for j in lista_af:
        if apellido_fd and apellido_fd in normalizar(j["nombre"]):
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

    # 1. Clasificación en vivo Primera División (Football-Data)
    resp_clasif = pedir_fd("competitions/PD/standings")
    comp_info = resp_clasif.get("competition", {})
    season_info = resp_clasif.get("season", {})
    temporada = int(season_info.get("startDate", "2026")[:4]) if season_info.get("startDate") else 2026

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

    # 2. Todos los partidos de la temporada 2026/27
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
        home = m.get("homeTeam", {})
        away = m.get("awayTeam", {})
        jornada = m.get("matchday")

        partidos.append({
            "fixture": {
                "id": m.get("id"),
                "date": m.get("utcDate"),
                "status": {
                    "short": st_short,
                    "elapsed": 90 if st_short == "FT" else (45 if st_short == "HT" else (60 if st_short == "LIVE" else 0))
                }
            },
            "league": {
                "id": 140,
                "name": "Primera División",
                "round": f"Regular Season - {jornada}" if jornada else "Liga"
            },
            "teams": {
                "home": {"id": home.get("id"), "name": home.get("shortName") or home.get("name"), "logo": home.get("crest")},
                "away": {"id": away.get("id"), "name": away.get("shortName") or away.get("name"), "logo": away.get("crest")}
            },
            "goals": {"home": score_ft.get("home"), "away": score_ft.get("away")}
        })

    if not partidos:
        partidos = datos_previos.get("partidos", [])

    # 3. Goleadores oficiales temporada actual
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

    # 4. Plantillas + Estadísticas detalladas por jugador (rotación de 4 clubes por ejecución)
    clubes_info = datos_previos.get("clubes", {})
    equipos_lista = [f["team"] for f in clasificacion]

    # Priorizar clubes sin plantilla o sin estadísticas detalladas todavía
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
        pendientes = ordenados[:4]
    else:
        pendientes = pendientes[:4]

    temporada_af = obtener_temporada_af() if pendientes else 2024
    mapa_af = mapear_equipos_af(temporada_af) if pendientes else {}

    for eq in pendientes:
        eq_id = str(eq["id"])
        time.sleep(6.5)
        detalle_eq = pedir_fd(f"teams/{eq_id}")
        squad_raw = detalle_eq.get("squad", [])

        time.sleep(6.5)
        fx_eq_resp = pedir_fd(f"teams/{eq_id}/matches?season={temporada}")
        partidos_club = []
        for m in fx_eq_resp.get("matches", []):
            st_short = mapa_estado.get(m.get("status", "SCHEDULED"), "NS")
            score_ft = m.get("score", {}).get("fullTime", {})
            h = m.get("homeTeam", {})
            a = m.get("awayTeam", {})
            comp = m.get("competition", {})
            partidos_club.append({
                "fixture": {
                    "id": m.get("id"),
                    "date": m.get("utcDate"),
                    "status": {"short": st_short, "elapsed": 90 if st_short == "FT" else 0}
                },
                "league": {
                    "name": comp.get("name") or "Competición",
                    "round": f"Jornada {m.get('matchday')}" if m.get("matchday") else (m.get("stage") or "")
                },
                "teams": {
                    "home": {"id": h.get("id"), "name": h.get("shortName") or h.get("name"), "logo": h.get("crest")},
                    "away": {"id": a.get("id"), "name": a.get("shortName") or a.get("name"), "logo": a.get("crest")}
                },
                "goals": {"home": score_ft.get("home"), "away": score_ft.get("away")}
            })

        # Buscar estadísticas detalladas del club en API-Football
        clave_busqueda = normalizar(eq.get("fullName") or eq.get("name"))
        af_match = mapa_af.get(clave_busqueda)
        if not af_match:
            for k, v in mapa_af.items():
                if clave_busqueda and (clave_busqueda in k or k in clave_busqueda):
                    af_match = v
                    break

        lista_jug_af = descargar_stats_jugadores_af(af_match["id"], temporada_af) if af_match else []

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
                "foto": match_jug.get("foto", "") if match_jug else "",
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
        "temporada_stats_jugadores": temporada_af,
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

    print(f"buen.futbol actualizado ({ahora}). Temporada {temporada}. Clubes con detalle: {sum(1 for c in clubes_info.values() if c.get('tiene_stats_detalladas'))}/20.")

if __name__ == "__main__":
    main()
