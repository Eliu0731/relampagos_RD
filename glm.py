"""Destellos del Geostationary Lightning Mapper (GLM) del GOES-19 sobre la República Dominicana.

Fuente: NOAA GOES-19 en AWS Open Data (bucket público noaa-goes19, producto GLM-L2-LCFA, un archivo cada 20 s,
sin clave). De cada archivo se guardan solo los destellos («flashes») con buena calidad (flash_quality_flag = 0)
dentro de la caja de RD: latitud, longitud y hora.

Un «día» es el día local de RD (UTC-4): de 00:00 a 24:00 hora de Santo Domingo.

    import glm
    d = glm.cargar()                       # el año que viene en el repositorio
    d = glm.descargar("2026-06-01", "2026-06-30", carpeta="trabajo_relampagos")   # otro periodo

Bajar un día son ~4 320 archivos (~1,4 GB que se leen y se descartan): en Colab tarda de 30 s a 1 min por día.
Lo bajado se guarda por día en `carpeta/glm_dias/` y no se vuelve a bajar.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
DATOS_REPO = AQUI / "datos" / "destellos_glm_rd.npz"
BUCKET = "https://noaa-goes19.s3.amazonaws.com"
PRODUCTO = "GLM-L2-LCFA"
OESTE, ESTE, SUR, NORTE = -72.3, -68.0, 17.3, 20.2      # caja de RD con margen (incluye el este de Haití)
UTC_RD = -4                                             # RD no cambia de hora
PRIMER_DIA = dt.date(2025, 4, 7)                        # GOES-19 es el GOES-Este operativo desde abril de 2025


def _sesion():
    import requests
    s = requests.Session()
    ad = requests.adapters.HTTPAdapter(pool_connections=64, pool_maxsize=64, max_retries=3)
    s.mount("https://", ad)
    s.headers["User-Agent"] = "relampagos-rd-colab/1.0"
    return s


def _claves(ses, prefijo: str) -> list[str]:
    import requests
    out, tok = [], None
    while True:
        u = f"{BUCKET}/?list-type=2&prefix={prefijo}"
        if tok:
            u += "&continuation-token=" + requests.utils.quote(tok)
        t = ses.get(u, timeout=60).text
        out += re.findall(r"<Key>([^<]+)</Key>", t)
        m = re.search(r"<NextContinuationToken>([^<]+)<", t)
        if not m:
            return out
        tok = m.group(1)


def _inicio_archivo(clave: str) -> int:
    a, d, h, mi, s = map(int, re.search(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})", clave).groups())
    t0 = dt.datetime(a, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(days=d - 1, hours=h, minutes=mi, seconds=s)
    return int(t0.timestamp())


def _leer(ses, clave: str):
    """Destellos de un archivo dentro de la caja: (lat, lon, t_epoch) o None si no se pudo leer."""
    import h5py
    for _ in range(4):
        try:
            b = ses.get(f"{BUCKET}/{clave}", timeout=60).content
            with h5py.File(io.BytesIO(b), "r") as f:
                la = f["flash_lat"][:]
                lo = f["flash_lon"][:]
                q = f["flash_quality_flag"][:]
                v = f["flash_time_offset_of_first_event"]
                tv = v[:].astype("f8")
                sf, ao = v.attrs.get("scale_factor"), v.attrs.get("add_offset")
                if sf is not None:
                    tv = tv * float(np.ravel(sf)[0]) + (float(np.ravel(ao)[0]) if ao is not None else 0.0)
            m = (la >= SUR) & (la <= NORTE) & (lo >= OESTE) & (lo <= ESTE) & (q == 0)
            return la[m].astype("f4"), lo[m].astype("f4"), (_inicio_archivo(clave) + tv[m]).astype("i8")
        except Exception:  # noqa: BLE001
            continue
    return None


def bajar_dia(dia: dt.date, carpeta: Path, ses=None, hilos: int = 48) -> Path:
    """Baja un día local (UTC-4) y guarda `carpeta/AAAA-MM-DD.npz` con lat, lon, t, archivos y leidos."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    fn = carpeta / f"{dia.isoformat()}.npz"
    if fn.exists():
        return fn
    ses = ses or _sesion()
    ini = dt.datetime(dia.year, dia.month, dia.day, tzinfo=dt.timezone.utc) - dt.timedelta(hours=UTC_RD)
    claves = []
    for h in range(24):
        t = ini + dt.timedelta(hours=h)
        claves += _claves(ses, f"{PRODUCTO}/{t.year}/{t.timetuple().tm_yday:03d}/{t.hour:02d}/")
    with ThreadPoolExecutor(hilos) as ex:
        res = list(ex.map(lambda k: _leer(ses, k), claves))
    ok = [r for r in res if r is not None]
    cat = (lambda i, dt_: np.concatenate([r[i] for r in ok]) if ok else np.zeros(0, dt_))
    np.savez_compressed(fn, lat=cat(0, "f4"), lon=cat(1, "f4"), t=cat(2, "i8"),
                        archivos=len(claves), leidos=len(ok))
    return fn


def _juntar(archivos: list[Path], d0: dt.date, d1: dt.date) -> dict:
    la, lo, tt, cob = [], [], [], {}
    for f in archivos:
        z = np.load(f)
        la.append(z["lat"]); lo.append(z["lon"]); tt.append(z["t"])
        cob[f.stem] = (int(z["archivos"] if "archivos" in z else z["nfiles"]), int(z["leidos"] if "leidos" in z else z["ok"]))
    return _armar(np.concatenate(la), np.concatenate(lo), np.concatenate(tt), d0, d1, cob)


def _armar(lat, lon, t, d0, d1, cobertura=None) -> dict:
    loc = t + UTC_RD * 3600
    epoch0 = int(dt.datetime(d0.year, d0.month, d0.day, tzinfo=dt.timezone.utc).timestamp())
    dia = ((loc - epoch0) // 86400).astype(np.int32)
    n_dias = (d1 - d0).days + 1
    m = (dia >= 0) & (dia < n_dias)
    o = np.argsort(t[m], kind="stable")
    return {"lat": lat[m][o].astype("f8"), "lon": lon[m][o].astype("f8"), "t": t[m][o], "dia": dia[m][o],
            "d0": d0, "d1": d1, "n_dias": n_dias, "cobertura": cobertura or {}}


def descargar(inicio, fin, carpeta="trabajo_relampagos", progreso=None, hilos: int = 48) -> dict:
    """Baja (o lee de la caché) los días de `inicio` a `fin` (fechas locales, incluidas)."""
    d0 = dt.date.fromisoformat(str(inicio)); d1 = dt.date.fromisoformat(str(fin))
    if d1 < d0:
        raise ValueError("La fecha final es anterior a la inicial.")
    if d0 < PRIMER_DIA:
        raise ValueError(f"El GLM del GOES-19 empieza el {PRIMER_DIA:%d/%m/%Y}; elige una fecha posterior.")
    if d1 >= dt.date.today():
        raise ValueError("La fecha final tiene que ser de ayer o antes (el día debe estar completo).")
    cdias = Path(carpeta) / "glm_dias"
    ses = _sesion()
    n = (d1 - d0).days + 1
    archivos = []
    for k in range(n):
        d = d0 + dt.timedelta(days=k)
        if progreso:
            progreso(k / n, f"bajando destellos GOES-19 del {d:%d/%m/%Y} (día {k + 1} de {n})")
        archivos.append(bajar_dia(d, cdias, ses, hilos))
    return _juntar(archivos, d0, d1)


def guardar_repo(d: dict, ruta: Path = DATOS_REPO) -> Path:
    """Guarda los destellos en un solo archivo compacto (coordenadas en pasos de ~7 m, hora en segundos)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    e0 = int(dt.datetime(d["d0"].year, d["d0"].month, d["d0"].day, tzinfo=dt.timezone.utc).timestamp()) \
        - UTC_RD * 3600
    qa = np.round((d["lat"] - SUR) / (NORTE - SUR) * 65535).astype(np.uint16)
    qo = np.round((d["lon"] - OESTE) / (ESTE - OESTE) * 65535).astype(np.uint16)
    dts = (d["t"] - e0).astype(np.uint32)
    cob = np.array([(k, v[0], v[1]) for k, v in sorted(d["cobertura"].items())],
                   dtype=[("dia", "U10"), ("archivos", "i4"), ("leidos", "i4")])
    np.savez_compressed(ruta, lat_q=qa, lon_q=qo, dt=dts, epoch0=e0, d0=str(d["d0"]), d1=str(d["d1"]),
                        cobertura=cob)
    return ruta


def cargar(ruta: Path = DATOS_REPO) -> dict:
    """Lee el archivo de destellos del repositorio."""
    z = np.load(ruta)
    lat = SUR + z["lat_q"].astype("f8") / 65535 * (NORTE - SUR)
    lon = OESTE + z["lon_q"].astype("f8") / 65535 * (ESTE - OESTE)
    t = int(z["epoch0"]) + z["dt"].astype("i8")
    cob = {str(r["dia"]): (int(r["archivos"]), int(r["leidos"])) for r in z["cobertura"]}
    return _armar(lat, lon, t, dt.date.fromisoformat(str(z["d0"])), dt.date.fromisoformat(str(z["d1"])), cob)


def periodo_repo(ruta: Path = DATOS_REPO):
    """(primer día, último día) del archivo del repositorio, o None si no está."""
    try:
        z = np.load(ruta)
        return dt.date.fromisoformat(str(z["d0"])), dt.date.fromisoformat(str(z["d1"]))
    except Exception:  # noqa: BLE001
        return None
