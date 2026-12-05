# -*- coding: utf-8 -*-
"""Puente WebSocket -> TCP para jugar Cristala (gamesow) con Ruffle en el navegador.

El juego habla con el servidor por sockets TCP y un navegador solo puede abrir WebSocket.
Ruffle redirige cada socket del juego a ws://127.0.0.1:18842/<host>/<puerto> (opcion
`socketProxy`) y este programa copia los bytes entre ese WebSocket y la conexion TCP real,
sin mirarlos ni guardarlos.

Seguridad:
  - Escucha solo en 127.0.0.1.
  - Solo acepta las paginas del juego (cabecera Origin).
  - Solo conecta a *.gamesow.com (o a las IP que se anadan con --permitir), nunca a la red local.
  - El registro (puente.log) lleva eventos y contadores de bytes, nunca el contenido.

Ademas:
  - Sirve por HTTP la carpeta `ruffle` (http://127.0.0.1:18842/ruffle/ruffle.js), para que el
    script cargue el Ruffle de este repositorio en lugar del oficial.
  - En Windows entrega las letras de las fuentes del sistema ya dibujadas (/glifos, ver
    glifos_windows.py).
  - Si el servidor de login acepta la conexion y se queda callado (pasa a veces, y el juego
    se quedaria en "Conectando con el servidor..."), abre otra por debajo. --sin-reintento
    lo desactiva.

Uso:
    python puente_cristala.py
    python puente_cristala.py --puerto 8891
    python puente_cristala.py --permitir 203.0.113.7

Solo biblioteca estandar, Python 3.8 o posterior.
"""
import argparse
import base64
import hashlib
import ipaddress
import os
import socket
import struct
import sys
import threading
import time
import urllib.parse

import glifos_windows

VERSION = '1.0'

# Constante de la norma de WebSocket (RFC 6455, 1.3).
GUID_WS = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'

ORIGENES_PERMITIDOS = {
    'https://res-mssp.gamesow.com',
    'http://res-mssp.gamesow.com',
}
DOMINIO_PERMITIDO = 'gamesow.com'
MAX_MARCO = 16 * 1024 * 1024        # un marco mayor que esto no es del juego: se corta
MAX_SALUDO = 16 * 1024

# Login: el servidor saluda primero y a veces se queda callado; ver Puente.bajada.
PUERTOS_SALUDO = {842}
ESPERA_SALUDO = 2.0         # s sin saludo tras conectar (lo normal son 0,1)
ESPERA_RESPUESTA = 4.0      # s sin respuesta a la primera peticion del juego
MAX_RECONEXIONES = 4

# Tipos de archivo que se sirven de la carpeta ruffle.
TIPOS_ARCHIVO = {
    '.js': 'text/javascript; charset=utf-8',
    '.wasm': 'application/wasm',
    '.map': 'application/json',
    '.json': 'application/json',
    '.txt': 'text/plain; charset=utf-8',
    '.md': 'text/plain; charset=utf-8',
}
CARPETA_RUFFLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ruffle')

OP_CONT, OP_TEXTO, OP_BIN, OP_CIERRE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA

_lock_log = threading.Lock()
# El registro sale por la consola y se guarda en puente.log, junto a este archivo.
ARCHIVO_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'puente.log')


def log(msg):
    linea = time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + msg
    with _lock_log:
        print(linea[11:], flush=True)
        try:
            with open(ARCHIVO_LOG, 'a', encoding='utf-8') as f:
                f.write(linea + '\n')
        except OSError:
            pass


def aceptacion_ws(clave):
    return base64.b64encode(hashlib.sha1((clave + GUID_WS).encode('ascii')).digest()).decode('ascii')


def leer_exacto(sock, n):
    """Lee exactamente n bytes, o None si la conexion se corta antes."""
    partes, falta = [], n
    while falta:
        try:
            trozo = sock.recv(min(falta, 65536))
        except OSError:
            return None
        if not trozo:
            return None
        partes.append(trozo)
        falta -= len(trozo)
    return b''.join(partes)


def responder_http(sock, estado, texto=''):
    cuerpo = texto.encode('utf-8')
    try:
        sock.sendall(('HTTP/1.1 %s\r\nContent-Type: text/plain; charset=utf-8\r\n'
                      'Content-Length: %d\r\nConnection: close\r\n\r\n' % (estado, len(cuerpo))).encode('ascii')
                     + cuerpo)
    except OSError:
        pass


def leer_saludo(sock):
    """Lee la peticion HTTP de apertura. Devuelve (ruta, cabeceras) o None."""
    pet = b''
    while b'\r\n\r\n' not in pet:
        try:
            trozo = sock.recv(4096)
        except socket.timeout:
            # Sirve para diagnosticar: el navegador abrio la conexion y no pidio nada (la tiene
            # retenida a la espera de permiso, o era de reserva), o mando algo que no es HTTP.
            if pet:
                log('SIN PETICION: una conexion mando %d bytes que no son una peticion (empieza por %s)'
                    % (len(pet), pet[:8].hex()))
            else:
                log('SIN PETICION: una conexion se abrio y no pidio nada (de reserva, o retenida por el navegador)')
            return None
        if not trozo:
            return None
        pet += trozo
        if len(pet) > MAX_SALUDO:
            return None
    lineas = pet.split(b'\r\n\r\n', 1)[0].decode('latin-1').split('\r\n')
    partes = lineas[0].split(' ')
    if len(partes) < 3 or partes[0] not in ('GET', 'OPTIONS'):
        return None
    cabeceras = {':metodo': partes[0]}
    for ln in lineas[1:]:
        if ':' in ln:
            k, v = ln.split(':', 1)
            cabeceras[k.strip().lower()] = v.strip()
    return partes[1], cabeceras


def leer_marco(sock):
    """Un marco WebSocket -> (opcode, datos, final), o None si se corto o es invalido."""
    cab = leer_exacto(sock, 2)
    if not cab:
        return None
    final = bool(cab[0] & 0x80)
    op = cab[0] & 0x0F
    enmascarado = bool(cab[1] & 0x80)
    largo = cab[1] & 0x7F
    if largo == 126:
        ext = leer_exacto(sock, 2)
        if not ext:
            return None
        largo = struct.unpack('>H', ext)[0]
    elif largo == 127:
        ext = leer_exacto(sock, 8)
        if not ext:
            return None
        largo = struct.unpack('>Q', ext)[0]
    if largo > MAX_MARCO or not enmascarado:   # la norma obliga al navegador a enmascarar
        return None
    mascara = leer_exacto(sock, 4)
    if not mascara:
        return None
    datos = leer_exacto(sock, largo) if largo else b''
    if datos is None:
        return None
    if largo:
        # XOR con la mascara repetida, de golpe (mucho mas rapido que byte a byte en Python)
        m = (mascara * (largo // 4 + 1))[:largo]
        datos = (int.from_bytes(datos, 'big') ^ int.from_bytes(m, 'big')).to_bytes(largo, 'big')
    return op, datos, final


def escribir_marco(sock, datos, op=OP_BIN):
    """Marco del servidor (sin mascara)."""
    n = len(datos)
    if n < 126:
        cab = struct.pack('>BB', 0x80 | op, n)
    elif n < 65536:
        cab = struct.pack('>BBH', 0x80 | op, 126, n)
    else:
        cab = struct.pack('>BBQ', 0x80 | op, 127, n)
    sock.sendall(cab + datos)


class Enlace:
    """La conexion TCP con el servidor del juego. Mientras dura el saludo se puede cambiar por otra."""

    def __init__(self, tcp, destino):
        self.tcp = tcp
        self.destino = destino
        self.cerrojo = threading.Lock()
        self.fin = False                # el navegador termino: ya no se reconecta
        self.t_conexion = time.time()
        self.t_peticion = None          # cuando envio el juego algo por esta conexion por ultima vez

    def enviar(self, datos):
        with self.cerrojo:
            self.tcp.sendall(datos)
            self.t_peticion = time.time()

    def cortar(self):
        with self.cerrojo:
            self.fin = True
            try:
                self.tcp.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def reconectar(self):
        """Cambia la conexion por una nueva. Devuelve False si el navegador ya habia terminado."""
        nueva = socket.create_connection(self.destino, timeout=10)
        nueva.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with self.cerrojo:
            if self.fin:
                nueva.close()
                return False
            vieja, self.tcp = self.tcp, nueva
            self.t_conexion = time.time()
            self.t_peticion = None
        try:
            vieja.close()
        except OSError:
            pass
        return True


class Puente:
    def __init__(self, puerto, ips_extra=(), origenes_extra=(), reintento=True, carpeta_ruffle=CARPETA_RUFFLE):
        self.puerto = puerto
        self.carpeta_ruffle = carpeta_ruffle
        self.ips_extra = {ipaddress.ip_address(ip) for ip in ips_extra}
        self.origenes = ORIGENES_PERMITIDOS | set(origenes_extra)
        self.fuentes_vistas = set()
        self.puertos_saludo = set(PUERTOS_SALUDO) if reintento else set()

    # ---------------------------------------------------------------- archivos de Ruffle
    def servir_archivo(self, cli, ruta, cab):
        """Atiende GET /ruffle/<archivo>. Devuelve False si la peticion no es de este tipo."""
        trozos = ruta.split('?', 1)[0].split('/')
        if len(trozos) != 3 or trozos[0] != '' or trozos[1] != 'ruffle' or not self.carpeta_ruffle:
            return False
        # Es Ruffle, nada privado: lo puede leer cualquier pagina.
        comunes = ('Access-Control-Allow-Origin: *\r\n'
                   'Access-Control-Allow-Private-Network: true\r\n'
                   'Cross-Origin-Resource-Policy: cross-origin\r\n'
                   'Connection: close\r\n')
        if cab[':metodo'] == 'OPTIONS':
            cli.sendall(('HTTP/1.1 204 No Content\r\nAccess-Control-Allow-Methods: GET\r\n'
                         'Access-Control-Allow-Headers: *\r\nAccess-Control-Max-Age: 600\r\n'
                         + comunes + '\r\n').encode('ascii'))
            return True
        nombre = trozos[2]
        tipo = TIPOS_ARCHIVO.get(os.path.splitext(nombre)[1].lower())
        # Solo un nombre de archivo sencillo: ni subcarpetas, ni '..', ni unidades.
        sencillo = (nombre and nombre[0].isalnum()
                    and all(c.isalnum() or c in '._-' for c in nombre) and '..' not in nombre)
        archivo = os.path.join(self.carpeta_ruffle, nombre)
        if not tipo or not sencillo or not os.path.isfile(archivo):
            log('ARCHIVO no encontrado: /ruffle/%s' % nombre[:60])
            responder_http(cli, '404 Not Found', 'no existe')
            return True
        with open(archivo, 'rb') as f:
            datos = f.read()
        cli.settimeout(60)
        cli.sendall(('HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %d\r\n'
                     'Cache-Control: no-cache\r\n' % (tipo, len(datos))
                     + comunes + '\r\n').encode('ascii') + datos)
        log('ARCHIVO /ruffle/%s (%d bytes)' % (nombre, len(datos)))
        return True

    def servir_glifos(self, cli, ruta, cab):
        """Atiende GET /glifos[/g<grosor>]?f=<fuente>&t=<tamano>&n=<0|1>&c=<0|1>&b=<bloque>
        (ver glifos_windows.py). Devuelve False si la peticion no es de este tipo."""
        camino, _, consulta = ruta.partition('?')
        if camino == '/glifos':
            grosor = 0
        elif camino.startswith('/glifos/g') and camino[9:].isdigit() and len(camino) <= 12:
            grosor = min(100, int(camino[9:]))
        else:
            return False
        origen = cab.get('origin', '')
        # Solo para las paginas del juego: otra web no tiene por que saber que fuentes hay instaladas.
        if origen not in self.origenes:
            responder_http(cli, '403 Forbidden', 'origen no permitido')
            return True
        comunes = ('Access-Control-Allow-Origin: %s\r\nVary: Origin\r\n'
                   'Access-Control-Allow-Private-Network: true\r\nConnection: close\r\n' % origen)
        if cab[':metodo'] == 'OPTIONS':
            cli.sendall(('HTTP/1.1 204 No Content\r\nAccess-Control-Allow-Methods: GET\r\n'
                         'Access-Control-Allow-Headers: *\r\nAccess-Control-Max-Age: 600\r\n'
                         + comunes + '\r\n').encode('ascii'))
            return True
        try:
            pares = dict(p.split('=', 1) for p in consulta.split('&') if '=' in p)
            familia = urllib.parse.unquote(pares['f'])
            tam, bloque = int(pares['t']), int(pares.get('b', '0'))
            negrita, cursiva = pares.get('n') == '1', pares.get('c') == '1'
            valida = (0 < len(familia) <= 60 and all(ch.isprintable() for ch in familia)
                      and glifos_windows.TAM_MIN <= tam <= glifos_windows.TAM_MAX and 0 <= bloque <= 255)
        except (KeyError, ValueError):
            valida = False
        if not valida:
            responder_http(cli, '400 Bad Request', 'peticion de letras invalida')
            return True
        texto = glifos_windows.bloque(familia, tam, negrita, cursiva, bloque, grosor) if glifos_windows.disponible() else None
        if texto is None:
            responder_http(cli, '404 Not Found', 'solo en Windows')
            return True
        cuerpo = texto.encode('ascii')
        cli.settimeout(30)
        cli.sendall(('HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: %d\r\n'
                     'Cache-Control: max-age=3600\r\n' % len(cuerpo) + comunes + '\r\n').encode('ascii') + cuerpo)
        clave = (familia.lower(), negrita, cursiva)
        if clave not in self.fuentes_vistas:
            self.fuentes_vistas.add(clave)
            log('LETRAS de Windows: %s%s%s%s%s' % (familia, ' negrita' if negrita else '', ' cursiva' if cursiva else '',
                                                 ' (grosor %d)' % grosor if grosor and not negrita else '',
                                                 '' if '\nfuente 1' in texto else ' (no instalada: las dibuja el navegador)'))
        return True

    # ---------------------------------------------------------------- reglas
    def destino_permitido(self, host, puerto):
        """Devuelve (ip, puerto) si el destino esta permitido; si no, lanza ValueError con el motivo."""
        if not (1 <= puerto <= 65535):
            raise ValueError('puerto invalido')
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None:
            if ip not in self.ips_extra:
                raise ValueError('IP %s no permitida (anadela con --permitir si es de gamesow)' % host)
            return str(ip), puerto
        host = host.lower().rstrip('.')
        if host != DOMINIO_PERMITIDO and not host.endswith('.' + DOMINIO_PERMITIDO):
            raise ValueError('%s no es un servidor de gamesow' % host)
        resuelta = ipaddress.ip_address(socket.gethostbyname(host))
        # Por si el DNS apuntara a la red local: ahi no se conecta nunca.
        if resuelta.is_private or resuelta.is_loopback or resuelta.is_link_local or resuelta.is_reserved:
            raise ValueError('%s resuelve a una direccion local (%s): rechazado' % (host, resuelta))
        return str(resuelta), puerto

    # ---------------------------------------------------------------- servidor
    def arrancar(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Uso exclusivo del puerto: en Windows, sin esto, dos programas podrian escuchar en el mismo.
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        srv.bind(('127.0.0.1', self.puerto))
        srv.listen(16)
        log('Puente Cristala %s escuchando en ws://127.0.0.1:%d  (Ctrl+C para salir)' % (VERSION, self.puerto))
        log('Destinos permitidos: *.%s%s' % (DOMINIO_PERMITIDO,
            (' + ' + ', '.join(sorted(map(str, self.ips_extra)))) if self.ips_extra else ''))
        if self.carpeta_ruffle and os.path.isfile(os.path.join(self.carpeta_ruffle, 'ruffle.js')):
            log('Ruffle local: http://127.0.0.1:%d/ruffle/ruffle.js  (%s)' % (self.puerto, self.carpeta_ruffle))
        else:
            log('Ruffle local: no hay (falta %s)' % os.path.join(self.carpeta_ruffle or '?', 'ruffle.js'))
        while True:
            cli, _ = srv.accept()
            threading.Thread(target=self.atender, args=(cli,), daemon=True).start()

    def atender(self, cli):
        tcp = None
        enlace = None
        etiqueta = '?'
        stats = {'t0': time.time(), 'subida': 0, 'bajada': 0, 'cierra': None, 'reconexiones': 0}
        try:
            cli.settimeout(15)
            saludo = leer_saludo(cli)
            if not saludo:
                responder_http(cli, '400 Bad Request', 'saludo invalido')
                return
            ruta, cab = saludo
            if cab.get('upgrade', '').lower() != 'websocket' or 'sec-websocket-key' not in cab:
                if not self.servir_glifos(cli, ruta, cab) and not self.servir_archivo(cli, ruta, cab):
                    responder_http(cli, '426 Upgrade Required', 'Esto es el puente de Cristala: solo WebSocket.')
                return
            if cab[':metodo'] != 'GET':
                responder_http(cli, '400 Bad Request', 'saludo invalido')
                return
            origen = cab.get('origin', '')
            if origen not in self.origenes:
                log('RECHAZADO origen %r (solo se aceptan paginas de gamesow)' % origen)
                responder_http(cli, '403 Forbidden', 'origen no permitido')
                return
            trozos = [t for t in ruta.split('?', 1)[0].split('/') if t]
            if trozos == ['ping']:
                # El script comprueba asi, antes de arrancar el juego, que llega al puente.
                resp = ('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                        'Sec-WebSocket-Accept: %s\r\n' % aceptacion_ws(cab['sec-websocket-key']))
                if cab.get('sec-websocket-protocol'):
                    resp += 'Sec-WebSocket-Protocol: %s\r\n' % cab['sec-websocket-protocol'].split(',')[0].strip()
                cli.sendall((resp + '\r\n').encode('ascii'))
                escribir_marco(cli, b'cristala-puente ' + VERSION.encode('ascii'), OP_TEXTO)
                escribir_marco(cli, struct.pack('>H', 1000), OP_CIERRE)
                log('Comprobacion del navegador: OK (la pagina del juego llega al puente)')
                return
            if len(trozos) != 2 or not trozos[1].isdigit():
                responder_http(cli, '400 Bad Request', 'ruta esperada: /<host>/<puerto>')
                return
            host, puerto = trozos[0], int(trozos[1])
            etiqueta = '%s:%d' % (host, puerto)
            try:
                destino = self.destino_permitido(host, puerto)
            except (ValueError, OSError) as e:
                log('RECHAZADO %s: %s' % (etiqueta, e))
                responder_http(cli, '403 Forbidden', str(e))
                return
            try:
                tcp = socket.create_connection(destino, timeout=10)
            except OSError as e:
                log('NO CONECTA %s: %s' % (etiqueta, e))
                responder_http(cli, '502 Bad Gateway', 'no se pudo conectar al servidor del juego')
                return
            tcp.settimeout(None)
            tcp.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

            # Ruffle pide el subprotocolo 'binary': si se pide hay que devolver uno, o el navegador corta.
            resp = ('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                    'Sec-WebSocket-Accept: %s\r\n' % aceptacion_ws(cab['sec-websocket-key']))
            protos = [p.strip() for p in cab.get('sec-websocket-protocol', '').split(',') if p.strip()]
            if protos:
                resp += 'Sec-WebSocket-Protocol: %s\r\n' % ('binary' if 'binary' in protos else protos[0])
            cli.sendall((resp + '\r\n').encode('ascii'))
            cli.settimeout(None)
            cli.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            log('CONECTADO %s' % etiqueta)

            enlace = Enlace(tcp, destino)
            vigilar = puerto in self.puertos_saludo
            hilo = threading.Thread(target=self.bajada, args=(enlace, cli, stats, vigilar, etiqueta), daemon=True)
            hilo.start()
            self.subida(cli, enlace, stats)
            # El navegador termino: se corta el TCP y se espera a la bajada para cerrar la cuenta de bytes.
            enlace.cortar()
            hilo.join(2)
        except Exception as e:      # noqa: BLE001 - un fallo de una conexion no debe tumbar el puente
            log('ERROR %s: %s' % (etiqueta, e))
        finally:
            for s in (cli, enlace.tcp if enlace else tcp):
                if s:
                    try:
                        s.close()
                    except OSError:
                        pass
            if tcp:
                log('CERRADO %s tras %.1f s | al servidor %d B, del servidor %d B | corto: %s%s'
                    % (etiqueta, time.time() - stats['t0'], stats['subida'], stats['bajada'],
                       stats['cierra'] or '?',
                       (' | reconexiones: %d' % stats['reconexiones']) if stats['reconexiones'] else ''))

    @staticmethod
    def bajada(enlace, cli, stats, vigilar=False, etiqueta='?'):
        """Servidor del juego -> navegador.

        Con `vigilar` (servidor de login): hasta que el servidor haya hablado dos veces por una
        misma conexion (saludo y respuesta), si se queda callado se cambia por una conexion nueva.
        El saludo nuevo llega al juego, que repite la peticion por su cuenta.
        """
        trozos = 0          # veces que ha hablado el servidor por la conexion actual
        try:
            while True:
                tcp = enlace.tcp
                vigilando = vigilar and trozos < 2 and stats['reconexiones'] < MAX_RECONEXIONES
                tcp.settimeout(0.25 if vigilando else None)
                try:
                    datos = tcp.recv(65536)
                except socket.timeout:
                    ahora = time.time()
                    if trozos == 0:
                        mudo = ahora - enlace.t_conexion > ESPERA_SALUDO
                        motivo = 'no saludo'
                    else:
                        mudo = enlace.t_peticion is not None and ahora - enlace.t_peticion > ESPERA_RESPUESTA
                        motivo = 'no respondio a la peticion'
                    if mudo:
                        if not enlace.reconectar():
                            break
                        stats['reconexiones'] += 1
                        trozos = 0
                        log('RECONECTADO %s: el servidor %s (reintento %d de %d)'
                            % (etiqueta, motivo, stats['reconexiones'], MAX_RECONEXIONES))
                    continue
                if not datos:
                    stats['cierra'] = stats['cierra'] or 'el servidor del juego'
                    break
                trozos += 1
                stats['bajada'] += len(datos)
                escribir_marco(cli, datos)
            try:
                escribir_marco(cli, struct.pack('>H', 1000), OP_CIERRE)
            except OSError:
                pass
        except OSError as e:
            stats['cierra'] = stats['cierra'] or ('error de red (%s)' % e)
        finally:
            for s in (cli, enlace.tcp):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    @staticmethod
    def subida(cli, enlace, stats):
        """Navegador -> servidor del juego."""
        pendiente = b''
        while True:
            marco = leer_marco(cli)
            if marco is None:
                stats['cierra'] = stats['cierra'] or 'el navegador (sin aviso)'
                return
            op, datos, final = marco
            if op == OP_CIERRE:
                stats['cierra'] = stats['cierra'] or 'el navegador'
                try:
                    escribir_marco(cli, datos[:2], OP_CIERRE)
                except OSError:
                    pass
                return
            if op == OP_PING:
                escribir_marco(cli, datos, OP_PONG)
                continue
            if op == OP_PONG:
                continue
            if op in (OP_BIN, OP_TEXTO, OP_CONT):
                pendiente += datos
                if len(pendiente) > MAX_MARCO:
                    return
                if final:
                    enlace.enviar(pendiente)
                    stats['subida'] += len(pendiente)
                    pendiente = b''


def main(argv=None):
    p = argparse.ArgumentParser(description='Puente WebSocket -> TCP para jugar Cristala con Ruffle.')
    p.add_argument('--puerto', type=int, default=18842, help='puerto local (por defecto 18842)')
    p.add_argument('--permitir', action='append', default=[], metavar='IP',
                   help='IP adicional de gamesow a la que se permite conectar (se puede repetir)')
    p.add_argument('--origen', action='append', default=[], metavar='URL',
                   help='origen web adicional permitido (solo para pruebas)')
    p.add_argument('--sin-reintento', action='store_true',
                   help='no reconectar cuando el servidor de login se queda mudo')
    p.add_argument('--ruffle', default=CARPETA_RUFFLE, metavar='CARPETA',
                   help='carpeta con los archivos de Ruffle que se sirven en /ruffle/ (por defecto: %(default)s)')
    a = p.parse_args(argv)
    try:
        Puente(a.puerto, a.permitir, a.origen, reintento=not a.sin_reintento,
               carpeta_ruffle=a.ruffle).arrancar()
    except KeyboardInterrupt:
        log('Puente detenido.')
    except OSError as e:
        log('No se pudo abrir el puerto %d: %s' % (a.puerto, e))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
