"""Un año de relámpagos sobre la República Dominicana: video de un fotograma por día.

Réplica para RD del video «A year of lightning» de Aaron Becker (mapped.earth): cada día se suman los destellos que
contó el Geostationary Lightning Mapper (GLM) del GOES-19, por celdas de pocos km, sobre un fondo oscuro con la
paleta azul a blanco; un reloj anual marca la fecha y un contador lleva el total de destellos sobre tierra.

    import glm, mapa_relampagos as mr
    d = glm.cargar()
    mr.generar(d, formato="vertical", salida="salida_relampagos")

Flujo: los destellos se pasan a UTM 19N, se cuentan por celda (y por provincia con la capa del IGN), y cada
fotograma suma el día. Lo fijo (fondo, capas, títulos, leyenda) se dibuja una vez; por fotograma solo cambian el
mapa, los destellos del día, el reloj y el contador. Se codifica con ffmpeg (H.264).
"""
from __future__ import annotations

import datetime as dt
import math
import os
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pyproj import Transformer
from scipy import ndimage

AQUI = Path(__file__).resolve().parent
FUENTES = AQUI / "fuentes"
PROVINCIAS = AQUI / "provincias.gpkg"
HAITI = AQUI / "datos" / "haiti.gpkg"
A_UTM = Transformer.from_crs(4326, 32619, always_xy=True)

MESES = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]
INICIALES = ["E", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
CREDITO_AUTOR = "@elisaurysuárez · inspirado en Aaron Becker"

# Colores (como el original: fondo casi negro, tierra azul noche, destellos de azul a blanco)
FONDO = (6, 9, 20)
TIERRA_VACIA = (13, 24, 52)
OTRA_TIERRA = (16, 20, 32)
CIAN = (126, 211, 255)
BLANCO = (238, 244, 255)
GRIS = (150, 162, 185)
PALETA = [(0.00, (13, 24, 52)), (0.18, (22, 44, 98)), (0.38, (30, 78, 160)), (0.58, (44, 128, 210)),
          (0.76, (96, 186, 240)), (0.90, (186, 232, 255)), (1.00, (250, 253, 255))]

SUAVIZADO_KM = 2.0
PIXEL_GLM = 0.08          # grados: separación de la malla en la que el GLM ubica los destellos sobre RD
FUENTE_GLM = {"corta": "NOAA GOES-19 · Geostationary Lightning Mapper",
              "credito": "Datos: NOAA GOES-19 GLM L2 (AWS Open Data)", "unidad": "destellos"}
FORMATOS = {"vertical": (1080, 1920), "cuadrado": (1080, 1080), "horizontal": (1920, 1080)}


# ============================================================================================= utilidades
def _f(peso: str, tam: float) -> ImageFont.FreeTypeFont:
    nombres = {"light": "IBMPlexMono-Light", "regular": "IBMPlexMono-Regular", "medium": "IBMPlexMono-Medium",
               "bold": "IBMPlexMono-SemiBold"}
    try:
        return ImageFont.truetype(str(FUENTES / f"{nombres[peso]}.ttf"), int(round(tam)))
    except OSError:
        return ImageFont.truetype("DejaVuSansMono.ttf", int(round(tam)))


def _lut() -> np.ndarray:
    x = np.linspace(0, 1, 256)
    pos = [p for p, _ in PALETA]
    return np.stack([np.interp(x, pos, [c[i] for _, c in PALETA]) for i in range(3)], 1).astype(np.float32) / 255


LUT = _lut()


def miles(n: int) -> str:
    return f"{int(n):,}".replace(",", " ")


def _sombra(dr, xy, txt, f, fill, anchor="la", r=2, alfa=150):
    x, y = xy
    for dx, dy in ((r, r), (0, r), (r, 0)):
        dr.text((x + dx, y + dy), txt, font=f, fill=(0, 0, 0, alfa), anchor=anchor)
    dr.text((x, y), txt, font=f, fill=fill, anchor=anchor)


# ============================================================================================= geometría
class Lienzo:
    """Formato del video y caja del mapa (en píxeles) para la extensión de RD en UTM 19N."""

    def __init__(self, formato: str, limites_utm, margen_km: float = 12.0):
        self.formato = formato
        self.W, self.H = FORMATOS[formato]
        self.s = min(self.W, self.H) / 1080.0
        x0, y0, x1, y1 = limites_utm
        m = margen_km * 1000
        x0, y0, x1, y1 = x0 - m, y0 - m, x1 + m, y1 + m
        W, H, s = self.W, self.H, self.s
        if formato == "vertical":
            caja = (30 * s, 540 * s, W - 30 * s, 1400 * s)
        elif formato == "cuadrado":
            caja = (24 * s, 230 * s, W - 24 * s, 900 * s)
        else:
            caja = (20 * s, 80 * s, 1330 * s, H - 70 * s)
        bw, bh = caja[2] - caja[0], caja[3] - caja[1]
        self.m_px = max((x1 - x0) / bw, (y1 - y0) / bh)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ccx, ccy = (caja[0] + caja[2]) / 2, (caja[1] + caja[3]) / 2
        self.mx0 = cx - ccx * self.m_px          # x UTM del píxel 0
        self.my0 = cy + ccy * self.m_px          # y UTM del píxel 0
        # recuadro del mapa ajustado a la extensión (sin bandas vacías)
        self.caja = (int(max(0, ccx - (x1 - x0) / 2 / self.m_px)), int(max(0, ccy - (y1 - y0) / 2 / self.m_px)),
                     int(min(W, ccx + (x1 - x0) / 2 / self.m_px)), int(min(H, ccy + (y1 - y0) / 2 / self.m_px)))

    def a_px(self, x, y):
        return (np.asarray(x) - self.mx0) / self.m_px, (self.my0 - np.asarray(y)) / self.m_px

    def px_a_utm(self, px, py):
        return self.mx0 + np.asarray(px) * self.m_px, self.my0 - np.asarray(py) * self.m_px


def _poligonos(geom):
    return list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]


def mascara(L: Lienzo, geom, sobre: int = 3) -> np.ndarray:
    """Máscara 0–1 con bordes suaves (se dibuja a `sobre`× y se reduce)."""
    img = Image.new("L", (L.W * sobre, L.H * sobre), 0)
    dr = ImageDraw.Draw(img)
    for p in _poligonos(geom):
        ex = np.c_[L.a_px(*np.asarray(p.exterior.coords)[:, :2].T)] * sobre
        dr.polygon([tuple(q) for q in ex], fill=255)
        for h in p.interiors:
            ih = np.c_[L.a_px(*np.asarray(h.coords)[:, :2].T)] * sobre
            dr.polygon([tuple(q) for q in ih], fill=0)
    return np.asarray(img.resize((L.W, L.H), Image.LANCZOS), np.float32) / 255


def lineas(dr, L: Lienzo, geom, fill, ancho):
    gs = getattr(geom, "geoms", [geom])
    for g in gs:
        if g.geom_type in ("Polygon",):
            partes = [g.exterior] + list(g.interiors)
        elif g.geom_type == "MultiPolygon":
            partes = [r for p in g.geoms for r in [p.exterior] + list(p.interiors)]
        else:
            partes = [g] if g.geom_type == "LineString" else list(getattr(g, "geoms", []))
        for r in partes:
            a = np.asarray(r.coords)[:, :2]
            if len(a) < 2:
                continue
            px, py = L.a_px(a[:, 0], a[:, 1])
            dr.line(list(zip(px.tolist(), py.tolist())), fill=fill, width=ancho, joint="curve")


# ============================================================================================= preparación
def preparar(d: dict, formato: str = "vertical", celda_km: float = 2.0, alrededores: bool = False,
             capas: dict | None = None, trabajo="trabajo_relampagos", titulo=None, subtitulo=None,
             progreso=None, repartir: bool | None = None) -> dict:
    """Todo lo que no cambia entre fotogramas."""
    import geopandas as gpd
    import shapely

    def paso(f, t):
        if progreso:
            progreso(f, t)

    capas = dict(capas or {})
    fuente = d.get("fuente") or FUENTE_GLM
    if repartir is None:                       # solo el GLM tiene la malla de píxeles
        repartir = d.get("fuente") is None
    paso(0.0, "límites provinciales")
    prov = gpd.read_file(PROVINCIAS).to_crs(32619)
    nom_col = "TOPONIMIA" if "TOPONIMIA" in prov.columns else prov.columns[0]
    rd = shapely.union_all(prov.geometry.values)
    try:
        haiti = shapely.union_all(gpd.read_file(HAITI).to_crs(32619).geometry.values).difference(rd.buffer(50))
    except Exception:  # noqa: BLE001
        haiti = None
    L = Lienzo(formato, rd.bounds)

    paso(0.05, "pasando los destellos a la cuadrícula")
    x, y = A_UTM.transform(d["lon"], d["lat"])
    # provincia de cada destello (−1 = fuera de RD)
    pid = np.full(len(x), -1, np.int16)
    for i, g in enumerate(prov.geometry.values):
        b = g.bounds
        m = (x >= b[0]) & (x <= b[2]) & (y >= b[1]) & (y <= b[3]) & (pid < 0)
        if m.any():
            idx = np.nonzero(m)[0]
            dentro = shapely.contains_xy(g, x[idx], y[idx])
            pid[idx[dentro]] = i
    en_rd = pid >= 0

    # El GLM ubica los destellos cerca del centro de sus píxeles (malla de ~0,08°, ~9 km sobre RD) y el mapa
    # mostraría esa malla en cuadritos. Para dibujar, cada destello se reparte al azar dentro de su píxel
    # (semilla fija); el conteo por provincia usa la posición original.
    if repartir:
        rng = np.random.default_rng(2026)
        jl = rng.uniform(-PIXEL_GLM / 2, PIXEL_GLM / 2, len(x))
        jo = rng.uniform(-PIXEL_GLM / 2, PIXEL_GLM / 2, len(x))
        x, y = A_UTM.transform(d["lon"] + jo, d["lat"] + jl)
    # cuadrícula de conteo, en metros UTM, cubriendo el recuadro del mapa
    c = celda_km * 1000.0
    gx0, gy1 = L.px_a_utm(L.caja[0], L.caja[1])
    gx1, gy0 = L.px_a_utm(L.caja[2], L.caja[3])
    nx, ny = int(math.ceil((gx1 - gx0) / c)), int(math.ceil((gy1 - gy0) / c))
    ix = np.floor((x - gx0) / c).astype(np.int64)
    iy = np.floor((gy1 - y) / c).astype(np.int64)
    dentro_g = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    usar = dentro_g & (en_rd if not alrededores else True)
    celda = np.where(usar, iy * nx + ix, -1)

    # coordenadas de la cuadrícula para cada píxel del recuadro (interpolación bilineal)
    x0, y0, x1, y1 = L.caja
    py, px = np.mgrid[y0:y1, x0:x1].astype(np.float64) + 0.5
    ux, uy = L.px_a_utm(px, py)
    gcoord = np.stack([(gy1 - uy) / c - 0.5, (ux - gx0) / c - 0.5])

    paso(0.15, "máscaras de tierra")
    m_rd = mascara(L, rd)
    m_ht = mascara(L, haiti) if haiti is not None and not haiti.is_empty else np.zeros_like(m_rd)

    # escala de color fija: con el acumulado del periodo completo
    total = np.bincount(celda[celda >= 0], minlength=nx * ny).reshape(ny, nx).astype(np.float32)
    # suavizado ligero (~2 km)
    sigma = max(0.8, SUAVIZADO_KM / celda_km)
    suav = ndimage.gaussian_filter(total, sigma)
    # rango de color con los valores sobre tierra de RD al final del periodo (como el original: lo más bajo
    # casi negro, lo más alto blanco)
    m_rd_v = m_rd[L.caja[1]:L.caja[3], L.caja[0]:L.caja[2]] > 0.5
    vals = ndimage.map_coordinates(suav, gcoord, order=1, mode="nearest")[m_rd_v]
    vals = vals[vals > 0]
    vmax = max(float(np.percentile(vals, 99.5)) if len(vals) else 1.0, 1.0)
    vmin = float(np.percentile(vals, 1.0)) if len(vals) else 0.0
    vmin = min(vmin, vmax / 4)

    # por provincia
    area = prov.geometry.area.values / 1e6
    conteo = np.bincount(pid[en_rd], minlength=len(prov))
    tabla = (gpd.pd.DataFrame({"provincia": prov[nom_col].astype(str).str.title().values,
                               "destellos": conteo, "area_km2": area.round(1)})
             .assign(por_km2=lambda t: (t.destellos / t.area_km2).round(2))
             .sort_values("destellos", ascending=False).reset_index(drop=True))

    paso(0.2, "capas de referencia")
    lim_d = {"rd": rd, "haiti": haiti, "prov": prov}
    est = capa_estatica(L, d, lim_d, capas, trabajo, celda_km, (vmin, vmax), titulo, subtitulo, alrededores, fuente)

    fondo = np.ones((L.H, L.W, 3), np.float32) * (np.array(FONDO, np.float32) / 255)
    otra = np.array(OTRA_TIERRA, np.float32) / 255
    fondo = fondo * (1 - m_ht[..., None]) + otra * m_ht[..., None]
    return {"L": L, "dia": d["dia"], "celda": celda, "nx": nx, "ny": ny, "gcoord": gcoord, "vmax": vmax, "vmin": vmin, "sigma": sigma,
            "m_rd": m_rd, "m_ht": m_ht, "fondo": fondo, "estatica": est, "en_rd": en_rd, "pid": pid,
            "x": x, "y": y, "tabla": tabla, "d0": d["d0"], "n_dias": d["n_dias"], "celda_km": celda_km,
            "alrededores": alrededores, "total_rd": int(en_rd.sum()), "cobertura": d.get("cobertura", {}), "fuente": fuente}


# ============================================================================================= capas fijas
def _bandera(dr, x, y, w, h):
    """Bandera civil dominicana (sin escudo): cruz blanca y cuarteles azul y rojo."""
    azul, rojo = (0, 45, 98, 255), (206, 17, 38, 255)
    c = w * 0.16
    dr.rectangle([x, y, x + w, y + h], fill=(255, 255, 255, 255))
    cw, ch = (w - c) / 2, (h - c) / 2
    dr.rectangle([x, y, x + cw, y + ch], fill=azul)
    dr.rectangle([x + cw + c, y, x + w, y + ch], fill=rojo)
    dr.rectangle([x, y + ch + c, x + cw, y + h], fill=rojo)
    dr.rectangle([x + cw + c, y + ch + c, x + w, y + h], fill=azul)


def _cajas_ocupadas(L: Lienzo):
    """Zonas donde no se ponen etiquetas (títulos, reloj, contador)."""
    W, H, s = L.W, L.H, L.s
    if L.formato == "horizontal":
        return [(1340 * s, 0, W, H)]
    return [(0, 0, W, L.caja[1] - 4), (0, L.caja[3] + 4, W, H)]


def capa_estatica(L: Lienzo, d, lim, capas, trabajo, celda_km, vmax, titulo, subtitulo, alrededores, fuente=FUENTE_GLM):
    import capas_rd as cp
    W, H, s = L.W, L.H, L.s
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lin = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dl = ImageDraw.Draw(lin)
    # costa de RD y Haití, límites provinciales y ríos
    if lim["haiti"] is not None:
        lineas(dl, L, lim["haiti"], (150, 170, 205, 70), max(1, int(1.2 * s)))
    if capas.get("provincias", True):
        lineas(dl, L, lim["prov"].geometry.boundary.union_all() if hasattr(lim["prov"].geometry, "union_all")
               else lim["prov"].geometry.boundary.unary_union, (200, 220, 255, 38), max(1, int(1.0 * s)))
    rios = cp.rios(capas.get("rios")) if capas.get("rios") else None
    if rios is not None and len(rios):
        for g in rios.to_crs(32619).geometry.values:
            lineas(dl, L, g, (170, 215, 255, 70), max(1, int(1.4 * s)))
    lineas(dl, L, lim["rd"], (190, 215, 255, 150), max(1, int(1.6 * s)))
    img = Image.alpha_composite(img, lin)
    dr = ImageDraw.Draw(img)

    ocupadas = _cajas_ocupadas(L)

    def libre(b):
        for (a0, b0, a1, b1) in ocupadas:
            if b[0] < a1 and a0 < b[2] and b[1] < b1 and b0 < b[3]:
                return False
        if b[0] < L.caja[0] or b[2] > L.caja[2] or b[1] < L.caja[1] or b[3] > L.caja[3]:
            return False
        ocupadas.append(b)
        return True

    def caja(x, y, t, f, anchor):
        b = dr.textbbox((x, y), t, font=f, anchor=anchor)
        return (b[0] - 4, b[1] - 3, b[2] + 4, b[3] + 3)

    trabajo = Path(trabajo)
    rd = lim["rd"]
    n_pue = capas.get("pueblos", 0) or 0
    if n_pue:
        f = _f("medium", 19 * s)
        for p in cp.pueblos(int(n_pue), trabajo, rd):
            px, py = map(float, L.a_px(p["x"], p["y"]))
            b = caja(px + 9 * s, py, p["nombre"], f, "lm")
            if not libre((px - 6 * s,) + b[1:]):
                continue
            r = 3.4 * s
            dr.ellipse([px - r, py - r, px + r, py + r], fill=(10, 14, 28, 220), outline=(255, 255, 255, 235),
                       width=max(1, int(1.6 * s)))
            _sombra(dr, (px + 9 * s, py), p["nombre"], f, (255, 255, 255, 240), "lm")
    n_pic = capas.get("picos", 0) or 0
    if n_pic:
        f = _f("regular", 16 * s)
        for p in cp.picos(int(n_pic), trabajo, rd):
            px, py = map(float, L.a_px(p["x"], p["y"]))
            txt = f"{p['nombre']} {miles(round(p['altura']))} m"
            b = caja(px + 9 * s, py, txt, f, "lm")
            if not libre((px - 7 * s,) + b[1:]):
                continue
            t = 5.5 * s
            dr.polygon([(px, py - t), (px - t, py + t * 0.8), (px + t, py + t * 0.8)], fill=(255, 226, 180, 235))
            _sombra(dr, (px + 9 * s, py), txt, f, (255, 226, 180, 235), "lm", r=1)
    n_mon = capas.get("montanas", 0) or 0
    if n_mon:
        f = _f("light", 17 * s)
        for p in cp.montanas(int(n_mon), trabajo, rd):
            px, py = map(float, L.a_px(p["x"], p["y"]))
            t = p["nombre"].upper()
            if libre(caja(px, py, t, f, "mm")):
                _sombra(dr, (px, py), t, f, (225, 205, 170, 200), "mm", r=1)

    # ---- títulos y leyenda ----
    titulo = titulo or "UN AÑO DE\nRELÁMPAGOS"
    t1, _, t2 = titulo.partition("\n")
    subtitulo = subtitulo or "cada destello sobre República\nDominicana, un fotograma por día"
    d0, d1 = d["d0"], d["d1"]
    if L.formato == "vertical":
        tx, ty, ft = 60 * s, 190 * s, 64 * s
    elif L.formato == "cuadrado":
        tx, ty, ft = 40 * s, 36 * s, 50 * s
    else:
        tx, ty, ft = 1390 * s, 70 * s, 62 * s
    fT = _f("medium", ft)
    dr.text((tx, ty), t1, font=fT, fill=BLANCO + (255,))
    if t2:
        dr.text((tx, ty + ft * 1.08), t2, font=fT, fill=CIAN + (255,))
    yb = ty + ft * (2.35 if t2 else 1.25)
    fw, fh = 64 * s, 42 * s
    _bandera(dr, tx, yb, fw, fh)
    fa = _f("regular", 17 * s); fl = _f("light", 14 * s)
    dr.text((tx + fw + 22 * s, yb + 2 * s), "@elisaurysuárez", font=fa, fill=BLANCO + (230,))
    dr.text((tx + fw + 22 * s, yb + 24 * s), "inspirado en Aaron Becker", font=fl, fill=GRIS + (220,))
    fs = _f("light", 17 * s)
    if L.formato == "vertical":
        sx, sy = 560 * s, ty + 30 * s
    elif L.formato == "cuadrado":
        sx, sy = 40 * s, yb + fh + 18 * s
        subtitulo = subtitulo.replace("\n", " ")
    else:
        sx, sy = tx, yb + fh + 24 * s
    dr.multiline_text((sx, sy), subtitulo, font=fs, fill=(200, 212, 232, 220), spacing=int(5 * s))

    # leyenda (barra de color)
    lx, ly, lw, lh = _pos_leyenda(L)
    bar = (LUT[np.linspace(0, 255, int(lw)).astype(int)] * 255).astype(np.uint8)
    seg = 7
    for k in range(seg):
        a, b = int(lw * k / seg), int(lw * (k + 1) / seg) - int(3 * s)
        col = tuple(int(v) for v in (LUT[int(255 * (k + 0.5) / seg)] * 255)) + (255,)
        dr.rectangle([lx + a, ly, lx + b, ly + lh], fill=col)
    fl2 = _f("light", 14 * s)
    vmin, vmax = vmax
    dr.text((lx, ly - 6 * s), f"{miles(round(vmin))} o menos" if vmin >= 1 else "0", font=fl2,
            fill=(210, 220, 235, 230), anchor="ld")
    dr.text((lx + lw, ly - 6 * s), f"{miles(round(vmax))}+", font=fl2, fill=(210, 220, 235, 230), anchor="rd")
    km = f"{celda_km:g}".replace(".", ",")
    dr.text((lx, ly + lh + 8 * s), f"{fuente['unidad']} por celda de {km} km, acumulado", font=fl2,
            fill=(200, 212, 232, 220))
    dr.text((lx, ly + lh + 28 * s), fuente["corta"], font=fl2,
            fill=(160, 172, 195, 200))

    # créditos
    fc = _f("light", 13 * s)
    lin1 = f"{fuente['credito']}, {d0:%d/%m/%Y}–{d1:%d/%m/%Y}, hora de RD · Límites: IGN-JJHM/ONE"
    extra = []
    if n_pic:
        extra.append("Alturas: MDT AWS Terrarium")
    if n_pue or n_pic or n_mon:
        extra.append("Nombres: GeoNames")
    if capas.get("rios"):
        extra.append("Ríos: derivados de SRTM")
    lin2 = " · ".join(extra + ([CREDITO_AUTOR] if L.formato != "horizontal" else []))
    if L.formato == "horizontal":
        cx, cy = 1390 * s, H - 64 * s
        for k, t in enumerate(_partir(lin1 + (" · " + lin2 if lin2 else ""), dr, fc, W - cx - 30 * s)
                              + [CREDITO_AUTOR]):
            dr.text((cx, cy + k * 18 * s - 18 * s * 2), t, font=fc, fill=(170, 180, 200, 200))
    else:
        lines = _partir(lin1, dr, fc, W - 60 * s) + ([lin2] if lin2 else [])
        for k, t in enumerate(lines):
            dr.text((W / 2, H - (len(lines) - k) * 19 * s - 14 * s), t, font=fc, fill=(170, 180, 200, 200),
                    anchor="ma")
    return img


def _partir(txt, dr, f, ancho):
    out, cur = [], ""
    for w in txt.split(" "):
        prueba = (cur + " " + w).strip()
        if dr.textlength(prueba, font=f) > ancho and cur:
            out.append(cur); cur = w
        else:
            cur = prueba
    if cur:
        out.append(cur)
    return out


def _pos_leyenda(L: Lienzo):
    s = L.s
    if L.formato == "vertical":
        return 600 * s, 1420 * s, 410 * s, 12 * s
    if L.formato == "cuadrado":
        return 640 * s, 958 * s, 400 * s, 11 * s
    return 1390 * s, 775 * s, 470 * s, 12 * s


def _pos_contador(L: Lienzo):
    s = L.s
    if L.formato == "vertical":
        return 60 * s, 1460 * s, 66 * s
    if L.formato == "cuadrado":
        return 40 * s, 925 * s, 52 * s
    return 1390 * s, 650 * s, 66 * s


def _pos_reloj(L: Lienzo):
    s = L.s
    if L.formato == "vertical":
        return 800 * s, 400 * s, 82 * s
    if L.formato == "cuadrado":
        return 930 * s, 118 * s, 66 * s
    return 1770 * s, 450 * s, 80 * s


# ============================================================================================= capas por fotograma
def capa_reloj(L: Lienzo, fecha: dt.date, img: Image.Image):
    s = L.s
    cx, cy, R = _pos_reloj(L)
    dr = ImageDraw.Draw(img)
    dr.ellipse([cx - R, cy - R, cx + R, cy + R], outline=CIAN + (255,), width=max(2, int(4 * s)))
    fi = _f("regular", 14 * s)
    for k, l in enumerate(INICIALES):
        a = 2 * math.pi * k / 12 - math.pi / 2
        dr.text((cx + (R + 22 * s) * math.cos(a), cy + (R + 22 * s) * math.sin(a)), l, font=fi,
                fill=(200, 212, 232, 220), anchor="mm")
    inicio = dt.date(fecha.year, 1, 1)
    dias = 366 if fecha.year % 4 == 0 else 365
    a = 2 * math.pi * (fecha - inicio).days / dias - math.pi / 2
    px, py = cx + R * math.cos(a), cy + R * math.sin(a)
    r = 7 * s
    dr.ellipse([px - r, py - r, px + r, py + r], fill=(255, 255, 255, 255))
    fM = _f("bold", 34 * s * R / (82 * s)); fY = _f("regular", 20 * s * R / (82 * s))
    dr.text((cx, cy - 10 * s), f"{fecha.day} {MESES[fecha.month - 1]}", font=fM, fill=(255, 255, 255, 255),
            anchor="mm")
    dr.text((cx, cy + 26 * s), str(fecha.year), font=fY, fill=(200, 212, 232, 230), anchor="mm")


def capa_contador(L: Lienzo, n: int, img: Image.Image, etiqueta: str):
    s = L.s
    x, y, tam = _pos_contador(L)
    dr = ImageDraw.Draw(img)
    dr.text((x, y), miles(n), font=_f("medium", tam), fill=CIAN + (255,), anchor="ls")
    dr.text((x, y + 30 * s), etiqueta, font=_f("light", 17 * s), fill=(200, 212, 232, 230), anchor="ls")


def capa_resumen(L: Lienzo, P: dict, img: Image.Image, alfa: float):
    """Las provincias con más destellos, más por km² y menos por km² (al final del video)."""
    if alfa <= 0:
        return
    s = L.s
    t = P["tabla"]
    mx = t.iloc[0]
    dens = t.sort_values("por_km2", ascending=False)
    md, mn = dens.iloc[0], dens.iloc[-1]
    def km2(v):
        return (f"{v:.0f}" if v >= 10 else f"{v:.1f}").replace(".", ",")
    lineas_ = [(f"Más {P['fuente']['unidad']}:", f"{mx.provincia} ({miles(mx.destellos)})"),
               ("Más por km²:", f"{md.provincia} ({km2(md.por_km2)}/km²)"),
               ("Menos por km²:", f"{mn.provincia} ({km2(mn.por_km2)}/km²)")]
    if L.formato == "vertical":
        x, y, paso_ = 60 * s, 1560 * s, 42 * s
    elif L.formato == "cuadrado":
        x, y, paso_ = 520 * s, 770 * s, 32 * s
    else:
        x, y, paso_ = 1390 * s, 860 * s, 34 * s
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(capa)
    k_ = 0.86 if L.formato != "vertical" else 1.0
    fa, fb = _f("light", 19 * s * k_), _f("medium", 21 * s * k_)
    for k, (a, b) in enumerate(lineas_):
        yy = y + k * paso_
        _sombra(dr, (x, yy), a, fa, (200, 212, 232, 255), r=1)
        _sombra(dr, (x + dr.textlength(a, font=fa) + 12 * s, yy - 1 * s), b, fb, (255, 255, 255, 255), r=1)
    if alfa < 1:
        capa.putalpha(capa.getchannel("A").point(lambda v: int(v * alfa)))
    img.alpha_composite(capa)


def _salpicar(A, x, y):
    H, W = A.shape
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0
    for dx, dy, w in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + dx, y0 + dy
        ok = (xi >= 0) & (xi < W) & (yi >= 0) & (yi < H)
        np.add.at(A.ravel(), yi[ok] * W + xi[ok], w[ok])


# ============================================================================================= fotogramas
class Pintor:
    def __init__(self, P: dict, destellos_dia=True, escala="log"):
        self.P = P
        self.L = P["L"]
        self.acum = np.zeros((P["ny"], P["nx"]), np.float32)
        self.cuenta = 0
        self.destellos_dia = destellos_dia
        self.escala = escala
        orden = np.argsort(P["dia"], kind="stable")
        self.orden = orden
        self.cortes = np.searchsorted(P["dia"][orden], np.arange(P["n_dias"] + 1))
        L = self.L
        self.px, self.py = L.a_px(P["x"], P["y"])
        x0, y0, x1, y1 = L.caja
        self.ventana = (slice(y0, y1), slice(x0, x1))
        self.est_np = np.asarray(P["estatica"], np.float32) / 255
        tierra = P["m_rd"] if not P["alrededores"] else np.clip(P["m_rd"] + 0.999, 0, 1)
        self.mask_datos = tierra[self.ventana]
        self.m_rd_v = P["m_rd"][self.ventana]

    def sumar(self, k: int):
        idx = self.orden[self.cortes[k]:self.cortes[k + 1]]
        c = self.P["celda"][idx]
        c = c[c >= 0]
        if len(c):
            self.acum += np.bincount(c, minlength=self.acum.size).reshape(self.acum.shape)
        self.cuenta += int(self.P["en_rd"][idx].sum())
        return idx

    def campo(self) -> np.ndarray:
        P = self.P
        a = ndimage.gaussian_filter(self.acum, P["sigma"])
        v = ndimage.map_coordinates(a, P["gcoord"], order=1, mode="nearest")
        lo, hi = P["vmin"], P["vmax"]
        if self.escala == "log":
            return np.clip((np.log1p(v) - math.log1p(lo)) / (math.log1p(hi) - math.log1p(lo)), 0, 1)
        return np.clip(np.sqrt(np.clip(v - lo, 0, None) / (hi - lo)), 0, 1)

    def fotograma(self, k: int, idx=None, brillo_dia: float = 1.0, resumen: float = 0.0) -> Image.Image:
        P, L = self.P, self.L
        img = P["fondo"].copy()
        v = self.campo()
        col = LUT[(v * 255).astype(np.int32)]
        # brillo suave alrededor de las zonas más activas (como el original)
        halo = ndimage.gaussian_filter(np.clip(v - 0.7, 0, 1) * 2.5, 6 * L.s)[..., None] * 0.22
        col = np.clip(col + halo * np.array([0.45, 0.75, 1.0], np.float32), 0, 1)
        if P["alrededores"]:
            # fuera de RD, los destellos más tenues
            mar = (1 - self.m_rd_v)[..., None]
            base = img[self.ventana]
            fuera = base + (col - LUT[0]) * 0.55 * np.clip(v[..., None] * 3, 0, 1)
            col = col * (1 - mar) + fuera * mar
            m = np.ones_like(self.m_rd_v)[..., None]
        else:
            m = self.mask_datos[..., None]
        img[self.ventana] = img[self.ventana] * (1 - m) + col * m
        # destellos del día: puntos blancos con un halo cian
        if self.destellos_dia and idx is not None and len(idx) and brillo_dia > 0:
            sel = idx if P["alrededores"] else idx[P["en_rd"][idx]]
            if len(sel):
                D = np.zeros((L.H, L.W), np.float32)
                _salpicar(D, self.px[sel], self.py[sel])
                n1 = ndimage.gaussian_filter(D, 0.9 * L.s)
                n2 = ndimage.gaussian_filter(D, 3.5 * L.s)
                g = (1 - np.exp(-(n1 * 1.6 + n2 * 2.5))) * brillo_dia
                glow = g[..., None] * np.array([0.80, 0.93, 1.0], np.float32)
                img = img + (1 - img) * glow
        img = img * (1 - self.est_np[..., 3:]) + self.est_np[..., :3] * self.est_np[..., 3:]
        out = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGB").convert("RGBA")
        fecha = P["d0"] + dt.timedelta(days=k)
        capa_reloj(L, fecha, out)
        capa_contador(L, self.cuenta, out, f"{P['fuente']['unidad']} sobre tierra en RD")
        capa_resumen(L, P, out, resumen)
        return out.convert("RGB")


def render(P: dict, salida: str, fps: int = 18, final_seg: float = 4.0, destellos_dia=True, escala="log",
           crf: int = 18, progreso=None) -> str:
    """Video MP4: un fotograma por día y el último día quieto `final_seg` segundos con el resumen."""
    L = P["L"]
    pin = Pintor(P, destellos_dia, escala)
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{L.W}x{L.H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt",
                             "yuv420p", "-crf", str(crf), "-preset", "medium", "-movflags", "+faststart", salida],
                            stdin=subprocess.PIPE)
    n = P["n_dias"]
    ultimo = None
    for k in range(n):
        idx = pin.sumar(k)
        fr = pin.fotograma(k, idx)
        proc.stdin.write(fr.tobytes())
        ultimo = idx
        if progreso and k % 5 == 0:
            progreso(k / n, f"fotograma {k + 1} de {n}")
    n_final = int(final_seg * fps)
    for j in range(n_final):
        brillo = max(0.0, 1 - j / (fps * 0.6))
        resumen = min(1.0, j / (fps * 0.8))
        fr = pin.fotograma(n - 1, ultimo, brillo, resumen)
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    proc.wait()
    final = pin.fotograma(n - 1, None, 0, 1.0)
    final.save(str(Path(salida).with_suffix(".png")))
    return salida


def cuadro(P: dict, k: int, destellos_dia=True, escala="log", resumen: float = 0.0) -> Image.Image:
    """Un fotograma suelto (para la vista previa): acumula hasta el día k."""
    pin = Pintor(P, destellos_dia, escala)
    idx = None
    for j in range(k + 1):
        idx = pin.sumar(j)
    return pin.fotograma(k, idx, 1.0, resumen)


def mp4_a_gif(mp4, gif, ancho=540, fps=15, colores=128):
    vf = (f"fps={fps},scale={ancho}:-2:flags=lanczos,split[a][b];[a]palettegen=max_colors={colores}:stats_mode=diff[p];"
          "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf", vf, "-loop", "0", gif], check=True)
    return os.path.getsize(gif) / 1e6


def generar(d: dict, formato="vertical", celda_km=2.0, alrededores=False, capas=None, fps=18, final_seg=4.0,
            destellos_dia=True, escala="log", gif=False, titulo=None, subtitulo=None,
            salida="salida_relampagos", trabajo="trabajo_relampagos", progreso=None) -> dict:
    Path(salida).mkdir(parents=True, exist_ok=True)

    def sub(a, b):
        return (lambda f, t: progreso(a + (b - a) * f, t)) if progreso else None

    P = preparar(d, formato, celda_km, alrededores, capas, trabajo, titulo, subtitulo, progreso=sub(0.0, 0.12))
    pref = "relampagos_rd_entln" if d.get("fuente") else "relampagos_rd"
    nombre = f"{pref}_{d['d0']:%Y%m%d}_{d['d1']:%Y%m%d}_{formato}"
    mp4 = str(Path(salida) / f"{nombre}.mp4")
    render(P, mp4, fps, final_seg, destellos_dia, escala, progreso=sub(0.12, 0.95))
    out = {"mp4": mp4, "png": str(Path(mp4).with_suffix(".png")), "P": P}
    csv = Path(salida) / f"{nombre}_provincias.csv"
    P["tabla"].to_csv(csv, index=False, encoding="utf-8-sig")
    out["csv"] = str(csv)
    if gif:
        if progreso:
            progreso(0.96, "GIF")
        out["gif"] = str(Path(mp4).with_suffix(".gif"))
        mp4_a_gif(mp4, out["gif"])
    if progreso:
        progreso(1.0, "listo")
    return out
