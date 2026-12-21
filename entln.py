"""Relámpagos de Earth Networks Total Lightning Network (ENTLN), hoy de AEM, desde un archivo propio.

ENTLN no tiene acceso público: los datos se compran o se piden a AEM (Sferic Maps Lightning Archive en CSV/KML,
Lightning Data Feed en CSV/JSON/UALF, o la Lightning API con clave). Este módulo lee el archivo que tengas y lo
deja igual que los datos del GLM para que el video sea el mismo.

Formatos que entiende (se detectan solos):
- CSV o TXT con encabezado: busca columnas de hora (timestamp, time, datetime, lightning_time, fecha…), latitud
  (latitude, lat), longitud (longitude, lon, long) y, si existe, el tipo (type, pulse_type, stroke_type, ic_cg,
  cloud…: 0/CG = nube-tierra, 1/IC = intranube) y la corriente pico (peak_current, amplitude, current, kA).
- JSON o JSON por líneas con esos mismos campos.
- UALF (texto separado por espacios, 25 columnas: versión, año, mes, día, hora, minuto, segundo, nanosegundos,
  latitud, longitud, corriente pico, …, indicador de nube en la columna 22).
- Varios archivos o un .zip con ellos.

La hora se toma en UTC (como entrega AEM) salvo que digas otra cosa; los días del video son días de RD (UTC−4).

    import entln
    d = entln.cargar(["/content/drive/MyDrive/entln_2025.csv"], tipo="todos")
"""
from __future__ import annotations

import datetime as dt
import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

import glm

TIPOS = {"todos": None, "nube-tierra": 0, "intranube": 1}
_HORA = ("timestamp", "time", "datetime", "date_time", "lightning_time", "lightningtime", "fecha_hora", "fecha",
         "utc", "time_utc", "flash_time", "pulse_time")
_LAT = ("latitude", "lat", "latitud", "y")
_LON = ("longitude", "lon", "long", "lng", "longitud", "x")
_TIPO = ("type", "pulse_type", "stroke_type", "flash_type", "lightning_type", "ic_cg", "cg_ic", "cloud",
         "cloud_indicator", "tipo")
_AMP = ("peak_current", "peakcurrent", "amplitude", "current", "peak_current_ka", "ka", "corriente")


def _col(cols, nombres):
    low = {c.lower().strip().replace(" ", "_"): c for c in cols}
    for n in nombres:
        if n in low:
            return low[n]
    for n in nombres:
        for k, c in low.items():
            if k.startswith(n):
                return c
    return None


def _tipo_num(s: pd.Series) -> pd.Series:
    if not pd.api.types.is_numeric_dtype(s):
        t = s.astype(str).str.strip().str.upper()
        return t.map(lambda v: 0 if v in ("0", "CG", "C", "G", "NUBE-TIERRA") else (1 if v in ("1", "IC", "IN", "I", "CC", "INTRANUBE") else np.nan))
    return pd.to_numeric(s, errors="coerce").where(lambda v: v.isin([0, 1]))


def _ualf(texto: str) -> pd.DataFrame | None:
    filas = []
    for ln in texto.splitlines():
        p = ln.split()
        if len(p) < 22 or not p[0].isdigit():
            continue
        try:
            t = dt.datetime(int(p[1]), int(p[2]), int(p[3]), int(p[4]), int(p[5]), int(p[6]),
                            tzinfo=dt.timezone.utc).timestamp() + int(p[7]) / 1e9
            filas.append((t, float(p[8]), float(p[9]), float(p[10]), int(p[21])))
        except (ValueError, IndexError):
            continue
    if not filas:
        return None
    a = np.array(filas)
    return pd.DataFrame({"t": a[:, 0], "lat": a[:, 1], "lon": a[:, 2], "amp": a[:, 3], "tipo": a[:, 4]})


def _tabla(df: pd.DataFrame, zona_horaria: str) -> pd.DataFrame:
    ch, cla, clo = _col(df.columns, _HORA), _col(df.columns, _LAT), _col(df.columns, _LON)
    if not (ch and cla and clo):
        raise ValueError("No encuentro las columnas de hora, latitud y longitud. Columnas del archivo: "
                         + ", ".join(map(str, df.columns[:20])))
    hora = df[ch]
    if pd.api.types.is_numeric_dtype(hora):            # segundos (o milisegundos) desde 1970
        v = hora.astype("f8")
        t = np.where(v > 1e11, v / 1000.0, v)
    else:
        ts = pd.to_datetime(hora, errors="coerce", utc=False)
        if ts.dt.tz is None:
            ts = ts.dt.tz_localize(zona_horaria)
        t = (ts.dt.tz_convert("UTC") - pd.Timestamp("1970-01-01", tz="UTC")).dt.total_seconds()
    out = pd.DataFrame({"t": t, "lat": pd.to_numeric(df[cla], errors="coerce"),
                        "lon": pd.to_numeric(df[clo], errors="coerce")})
    ct, ca = _col(df.columns, _TIPO), _col(df.columns, _AMP)
    out["tipo"] = _tipo_num(df[ct]) if ct else np.nan
    out["amp"] = pd.to_numeric(df[ca], errors="coerce") if ca else np.nan
    return out


def _leer_uno(nombre: str, datos: bytes, zona_horaria: str) -> pd.DataFrame:
    texto = datos.decode("utf-8", errors="replace")
    ini = texto.lstrip()[:1]
    if ini in ("[", "{"):
        try:
            j = json.loads(texto)
            filas = j if isinstance(j, list) else next((v for v in j.values() if isinstance(v, list)), [j])
        except json.JSONDecodeError:
            filas = [json.loads(l) for l in texto.splitlines() if l.strip()]
        return _tabla(pd.json_normalize(filas), zona_horaria)
    u = _ualf(texto) if texto[:1].isdigit() and len(texto.split("\n", 1)[0].split()) >= 22 else None
    if u is not None:
        return u
    sep = ";" if texto.split("\n", 1)[0].count(";") > texto.split("\n", 1)[0].count(",") else ","
    return _tabla(pd.read_csv(io.StringIO(texto), sep=sep, low_memory=False), zona_horaria)


def leer(archivos, zona_horaria: str = "UTC") -> pd.DataFrame:
    """Une todos los archivos (o .zip) en una tabla t (UTC epoch), lat, lon, tipo (0 CG, 1 IC), amp (kA)."""
    if isinstance(archivos, (str, Path, bytes)):
        archivos = [archivos]
    partes = []
    for a in archivos:
        if isinstance(a, tuple):                         # (nombre, bytes) desde el panel
            nombre, datos = a
        else:
            nombre, datos = str(a), Path(a).read_bytes()
        if nombre.lower().endswith(".zip"):
            z = zipfile.ZipFile(io.BytesIO(datos))
            for n in z.namelist():
                if not n.endswith("/") and not n.startswith("__MACOSX"):
                    partes.append(_leer_uno(n, z.read(n), zona_horaria))
        else:
            partes.append(_leer_uno(nombre, datos, zona_horaria))
    if not partes:
        raise ValueError("No hay archivos de ENTLN para leer.")
    df = pd.concat(partes, ignore_index=True).dropna(subset=["t", "lat", "lon"])
    return df.drop_duplicates(subset=["t", "lat", "lon"])


def cargar(archivos, tipo: str = "todos", zona_horaria: str = "UTC", inicio=None, fin=None) -> dict:
    """Datos de ENTLN con el mismo formato que glm.cargar(). Sin inicio/fin se usa el periodo del archivo."""
    df = leer(archivos, zona_horaria)
    df = df[(df.lat >= glm.SUR) & (df.lat <= glm.NORTE) & (df.lon >= glm.OESTE) & (df.lon <= glm.ESTE)]
    if TIPOS.get(tipo) is not None:
        if df["tipo"].isna().all():
            raise ValueError("El archivo no trae el tipo de relámpago (nube-tierra o intranube); elige «todos».")
        df = df[df["tipo"] == TIPOS[tipo]]
    if df.empty:
        raise ValueError("No quedó ningún relámpago dentro de la caja de RD.")
    t = df["t"].to_numpy("f8").astype("i8")
    loc = pd.to_datetime(t + glm.UTC_RD * 3600, unit="s")
    d0 = dt.date.fromisoformat(str(inicio)) if inicio else loc.min().date()
    d1 = dt.date.fromisoformat(str(fin)) if fin else loc.max().date()
    d = glm._armar(df["lat"].to_numpy("f8"), df["lon"].to_numpy("f8"), t, d0, d1, {})
    nombre = {"todos": "relámpagos", "nube-tierra": "descargas nube-tierra", "intranube": "relámpagos intranube"}[tipo]
    d["fuente"] = {"corta": "Earth Networks Total Lightning Network (ENTLN) · AEM",
                   "credito": f"Datos: ENTLN de AEM (Earth Networks), {nombre}",
                   "unidad": "relámpagos" if tipo != "nube-tierra" else "descargas"}
    return d
