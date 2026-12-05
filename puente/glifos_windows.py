# -*- coding: utf-8 -*-
"""Letras de las fuentes del sistema dibujadas por Windows (GDI), para Ruffle.

El juego escribe con Arial, SimSun y MS PGothic a 10-14 px. A esos tamanos Windows ajusta
cada letra a la rejilla de pixeles; un navegador solo las suaviza y quedan borrosas. Flash
dejaba dibujarlas a Windows, y esto hace lo mismo: las pide a GDI y el puente las entrega.

bloque(familia, tam, negrita, cursiva, bloque, grosor) devuelve las 256 letras del bloque
Unicode `bloque` a `tam` pixeles, como texto:

    cristala-glifos 1
    fuente 1 asc <pixeles sobre la linea base> alto <alto de linea>
    g <codigo> <avance> <x> <y> <ancho> <alto> <cobertura en hexadecimal, fila a fila>

x, y: esquina de la imagen respecto a la pluma sobre la linea base (y negativa = arriba).
Una letra sin tinta lleva ancho y alto 0 y '-' por cobertura. Las letras que la fuente no
tiene no salen. Si la fuente no esta instalada la segunda linea es 'fuente 0'.

`grosor` (0-100) engorda los trazos: cada pixel de letra pinta el de su derecha con ese
tanto por ciento. Con 0 quedan como las da Windows, de 1 pixel, que en pantallas de mucha
resolucion se ve muy fino. La negrita no se toca.

Solo biblioteca estandar. Fuera de Windows, disponible() devuelve False.
"""
import sys
import threading

_CERROJO = threading.Lock()
_CACHE = {}
_MAX_CACHE = 600
_gdi = None

TAM_MIN, TAM_MAX = 6, 40


def disponible():
    return sys.platform == 'win32'


def _preparar():
    """Declara las funciones de GDI que se usan (una sola vez)."""
    global _gdi
    if _gdi is not None:
        return _gdi
    import ctypes
    from ctypes import wintypes
    g = ctypes.windll.gdi32

    class TEXTMETRICW(ctypes.Structure):
        _fields_ = ([(n, ctypes.c_long) for n in (
            'tmHeight', 'tmAscent', 'tmDescent', 'tmInternalLeading', 'tmExternalLeading', 'tmAveCharWidth',
            'tmMaxCharWidth', 'tmWeight', 'tmOverhang', 'tmDigitizedAspectX', 'tmDigitizedAspectY')]
            + [(n, ctypes.c_wchar) for n in ('tmFirstChar', 'tmLastChar', 'tmDefaultChar', 'tmBreakChar')]
            + [(n, ctypes.c_ubyte) for n in ('tmItalic', 'tmUnderlined', 'tmStruckOut', 'tmPitchAndFamily', 'tmCharSet')])

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [('biSize', wintypes.DWORD), ('biWidth', ctypes.c_long), ('biHeight', ctypes.c_long),
                    ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                    ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', ctypes.c_long),
                    ('biYPelsPerMeter', ctypes.c_long), ('biClrUsed', wintypes.DWORD), ('biClrImportant', wintypes.DWORD)]

    g.CreateCompatibleDC.restype = wintypes.HDC
    g.CreateCompatibleDC.argtypes = [wintypes.HDC]
    g.DeleteDC.argtypes = [wintypes.HDC]
    g.CreateFontW.restype = wintypes.HFONT
    g.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
    g.CreateDIBSection.restype = wintypes.HBITMAP
    g.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                   wintypes.HANDLE, wintypes.DWORD]
    g.SelectObject.restype = wintypes.HGDIOBJ
    g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    g.GetTextFaceW.argtypes = [wintypes.HDC, ctypes.c_int, wintypes.LPWSTR]
    g.GetTextMetricsW.argtypes = [wintypes.HDC, ctypes.POINTER(TEXTMETRICW)]
    g.GetGlyphIndicesW.restype = wintypes.DWORD
    g.GetGlyphIndicesW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.WORD), wintypes.DWORD]
    g.GetCharWidth32W.argtypes = [wintypes.HDC, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_int)]
    g.SetTextColor.argtypes = [wintypes.HDC, wintypes.DWORD]
    g.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
    g.TextOutW.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.LPCWSTR, ctypes.c_int]
    g.GdiFlush.argtypes = []
    _gdi = (ctypes, wintypes, g, TEXTMETRICW, BITMAPINFOHEADER)
    return _gdi


def bloque(familia, tam, negrita, cursiva, num, grosor=0):
    """Las letras del bloque `num` (256 codigos) de una fuente. Devuelve el texto de la respuesta."""
    if not disponible():
        return None
    grosor = 0 if negrita else max(0, min(100, int(grosor)))
    clave = (familia.lower(), tam, bool(negrita), bool(cursiva), num, grosor)
    with _CERROJO:
        if clave in _CACHE:
            return _CACHE[clave]
        texto = _dibujar(familia, tam, negrita, cursiva, num, grosor)
        if len(_CACHE) >= _MAX_CACHE:
            _CACHE.clear()
        _CACHE[clave] = texto
        return texto


def _engordar(filas, grosor):
    """Pinta el pixel a la derecha de cada pixel de letra con `grosor` por ciento de su valor.
    Recibe y devuelve las filas de una letra; las devueltas tienen un pixel mas de ancho."""
    tabla = bytes((v * grosor + 50) // 100 for v in range(256))
    return [bytes(map(max, f + b'\0', (b'\0' + f).translate(tabla))) for f in filas]


def _dibujar(familia, tam, negrita, cursiva, num, grosor=0):
    ctypes, wintypes, g, TEXTMETRICW, BITMAPINFOHEADER = _preparar()
    cabecera = 'cristala-glifos 1\n'
    dc = g.CreateCompatibleDC(None)
    # Altura negativa: alto de la letra en pixeles, como el tamano de un campo de texto de Flash.
    # Calidad 4 (ANTIALIASED_QUALITY): lo que diga la fuente; las del juego, a sus tamanos, sin suavizar.
    fuente = g.CreateFontW(-tam, 0, 0, 0, 700 if negrita else 400, 1 if cursiva else 0, 0, 0, 1, 0, 0, 4, 0, familia)
    anterior_fuente = g.SelectObject(dc, fuente)
    mapa = anterior_mapa = None
    try:
        nombre = ctypes.create_unicode_buffer(64)
        g.GetTextFaceW(dc, 64, nombre)
        if nombre.value.lower() != familia.lower():
            return cabecera + 'fuente 0\n'       # no esta instalada: Windows pondria otra en su lugar
        tm = TEXTMETRICW()
        g.GetTextMetricsW(dc, ctypes.byref(tm))
        codigos = [c for c in range(num * 256, num * 256 + 256)
                   if c >= 32 and c != 0x7F and not (0x80 <= c <= 0x9F) and not (0xD800 <= c <= 0xDFFF) and c < 0xFFFE]
        lineas = [cabecera + 'fuente 1 asc %d alto %d\n' % (tm.tmAscent, tm.tmHeight)]
        if not codigos:
            return lineas[0]
        cadena = ''.join(map(chr, codigos))
        indices = (wintypes.WORD * len(codigos))()
        g.GetGlyphIndicesW(dc, cadena, len(codigos), indices, 1)     # 1: marca con 0xFFFF las que no tiene
        anchos = (ctypes.c_int * 256)()
        g.GetCharWidth32W(dc, num * 256, num * 256 + 255, anchos)

        margen_x, margen_y = tam + 2, 2
        cw, ch = tam * 3 + 8, tm.tmHeight + 6
        W, H = cw * 16, ch * 16
        cab = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), W, -H, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        mapa = g.CreateDIBSection(dc, ctypes.byref(cab), 0, ctypes.byref(bits), None, 0)
        if not mapa:
            return cabecera + 'fuente 0\n'
        anterior_mapa = g.SelectObject(dc, mapa)
        g.SetBkMode(dc, 1)                 # fondo transparente (el mapa ya esta en negro)
        g.SetTextColor(dc, 0x00FFFFFF)     # blanco: el verde de cada pixel es la cobertura de la letra
        presentes = []
        for i, c in enumerate(codigos):
            if indices[i] == 0xFFFF:
                continue
            celda = c - num * 256
            g.TextOutW(dc, (celda % 16) * cw + margen_x, (celda // 16) * ch + margen_y, chr(c), 1)
            presentes.append(c)
        g.GdiFlush()
        plano = ctypes.string_at(bits, W * H * 4)[1::4]
        for c in presentes:
            celda = c - num * 256
            x0, y0 = (celda % 16) * cw, (celda // 16) * ch
            filas = [plano[(y0 + r) * W + x0:(y0 + r) * W + x0 + cw] for r in range(ch)]
            con_tinta = [r for r in range(ch) if filas[r].strip(b'\0')]
            avance = anchos[celda]
            if not con_tinta:
                lineas.append('g %d %d 0 0 0 0 -\n' % (c, avance))
                continue
            arriba, abajo = con_tinta[0], con_tinta[-1]
            izq = min(cw - len(filas[r].lstrip(b'\0')) for r in con_tinta)
            der = max(len(filas[r].rstrip(b'\0')) for r in con_tinta)
            trozos = [filas[r][izq:der] for r in range(arriba, abajo + 1)]
            if grosor:
                trozos = _engordar(trozos, grosor)
                der += 1
            cuerpo = b''.join(trozos)
            lineas.append('g %d %d %d %d %d %d %s\n' % (c, avance, izq - margen_x, arriba - margen_y - tm.tmAscent,
                                                       der - izq, abajo - arriba + 1, cuerpo.hex()))
        return ''.join(lineas)
    finally:
        if anterior_mapa:
            g.SelectObject(dc, anterior_mapa)
        if mapa:
            g.DeleteObject(mapa)
        g.SelectObject(dc, anterior_fuente)
        g.DeleteObject(fuente)
        g.DeleteDC(dc)


if __name__ == '__main__':
    # python glifos_windows.py Arial 12 [grosor] : ensena el bloque 0 en la consola, para comprobarlo a ojo
    fam = sys.argv[1] if len(sys.argv) > 1 else 'Arial'
    t = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    res = bloque(fam, t, False, False, 0, int(sys.argv[3]) if len(sys.argv) > 3 else 0)
    lin = res.splitlines()
    print(lin[0], '|', lin[1], '|', len(lin) - 2, 'letras |', len(res), 'bytes')
    for l in lin[2:]:
        p = l.split(' ')
        if chr(int(p[1])) in 'Agm':
            w, h = int(p[5]), int(p[6])
            print('letra', chr(int(p[1])), 'avance', p[2], 'x', p[3], 'y', p[4], '%dx%d' % (w, h))
            d = bytes.fromhex(p[7])
            for r in range(h):
                print('   ' + ''.join('#' if v > 170 else '+' if v > 60 else '.' for v in d[r * w:(r + 1) * w]))
