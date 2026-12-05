// ==UserScript==
// @name         Cristala con Ruffle
// @namespace    cristala-ruffle
// @version      1.0
// @description  Juega a Cristala (gamesow) en un navegador actual, con Ruffle en lugar de Flash Player.
// @author       YucaWick
// @license      MIT
// @match        https://www.gamesow.com/playgame/3/*
// @match        https://res-mssp.gamesow.com/bin/WebLaucher.html*
// @match        http://res-mssp.gamesow.com/bin/WebLaucher.html*
// @run-at       document-start
// @grant        none
// ==/UserScript==

/*
 * En la página del servidor (gamesow.com/playgame/3/...) saca el juego del marco y lo abre a
 * ventana completa. En la página del juego (res-mssp.gamesow.com/bin/WebLaucher.html) pone
 * Ruffle donde iba Flash, con los mismos parámetros que la página oficial.
 *
 * Necesita el puente (puente_cristala.py) abierto: el juego habla con el servidor por TCP y el
 * navegador no puede. El script no envía nada a ningún otro sitio.
 */
(function () {
  'use strict';

  // ------------------------------------------------------------------ ajustes
  var PUENTE = 'ws://127.0.0.1:18842';
  // Ruffle se carga del puente (carpeta ruffle del repositorio). Si no está, del oficial, que
  // funciona pero carga más lento, va a tirones y no entiende los ajustes de abajo.
  var RUFFLE_LOCAL = 'http://127.0.0.1:18842/ruffle/ruffle.js';
  var RUFFLE_OFICIAL = 'https://unpkg.com/@ruffle-rs/ruffle@nightly/ruffle.js';

  // true: un píxel del juego es un píxel de la pantalla (nítido; con Windows al 125 % o al 150 %
  // todo se ve más pequeño). false: se amplía como el resto de la página (más grande y borroso).
  var PIXEL_REAL = true;
  // true: textos con las fuentes del sistema que pide el juego (Arial, SimSun, MS PGothic), con
  // negrita, símbolos y chino. false: la fuente única que trae Ruffle.
  var TEXTO_DEL_SISTEMA = true;
  // true (solo Windows): las letras las dibuja Windows, ajustadas al píxel como hacía Flash, y el
  // puente se las pasa a Ruffle. false: las dibuja el navegador, más suaves y apagadas.
  var TEXTO_DE_WINDOWS = true;
  // Grosor de esas letras, de 0 a 100. Con 0 salen como en Flash, con trazos de 1 píxel, que en
  // pantallas de mucha resolución cuesta leer. Con 100 quedan casi en negrita.
  var GROSOR_LETRAS = 60;

  // Mejoras del Ruffle de este repositorio. Apagar una solo si algo falla.
  var ARREGLO_TIRONES = true;   // no recorre cada fotograma los miles de clips que están parados
  var LECTOR_RAPIDO = true;     // lee las tablas JSON del juego sin pasar por los lectores del juego
  var PIXEL_EN_CPU = true;      // resuelve sin la tarjeta gráfica el píxel que el juego mira al caminar

  // Servidores a los que se conecta el juego (host, puerto). El de mundo sale de server_id:
  // S165 -> s165-mssp.gamesow.com:999. Si alguno usa otro, añadirlo aquí; si es una IP, arrancar
  // además el puente con --permitir <IP>.
  var SERVIDORES = [
    ['login-mssp.gamesow.com', 843],   // política de seguridad
    ['login-mssp.gamesow.com', 842]    // login
  ];
  var PUERTO_MUNDO = 999;

  // ------------------------------------------------------------------ página del servidor
  if (location.hostname === 'www.gamesow.com') {
    // Dentro del marco el navegador no deja hablar con programas del PC: se abre fuera.
    var saltar = function () {
      var marco = document.getElementById('gameif');
      if (marco && /^https?:\/\/res-mssp\.gamesow\.com\/bin\/WebLaucher\.html/.test(marco.src)) {
        location.replace(marco.src);
        return true;
      }
      return false;
    };
    if (!saltar()) {
      document.addEventListener('DOMContentLoaded', saltar);
    }
    return;
  }

  // ------------------------------------------------------------------ página del juego
  if (window.top !== window.self) {
    console.warn('[Cristala Ruffle] El juego está dentro de un marco; abre esta página directamente.');
  }

  // Lo mismo que le pasa la página oficial a Flash:
  //   bin=<bin>  sid=<server_id>  sidn=server_id  sso=escape(query string)
  var qs = location.search.replace(/^\?/, '');
  var params = new URLSearchParams(qs);
  var flashvars = 'bin=' + encodeURIComponent(params.get('bin') || '') +
                  '&sid=' + encodeURIComponent(params.get('server_id') || '') +
                  '&sidn=server_id' +
                  '&sso=' + escape(qs);

  var numServidor = /^S(\d+)$/i.exec(params.get('server_id') || '');
  if (numServidor) {
    SERVIDORES.push(['s' + numServidor[1] + '-mssp.gamesow.com', PUERTO_MUNDO]);
  }

  var grosor = Math.max(0, Math.min(100, Math.round(GROSOR_LETRAS) || 0));

  window.RufflePlayer = window.RufflePlayer || {};
  window.RufflePlayer.config = {
    socketProxy: SERVIDORES.map(function (s) {
      return { host: s[0], port: s[1], proxyUrl: PUENTE + '/' + s[0] + '/' + s[1] };
    }),
    // Algunos pasos del juego (conectar con el mundo) pasan de los 15 s que Ruffle da por defecto.
    maxExecutionDuration: 3600,
    // Como la página oficial: el juego se adapta al tamaño de la ventana.
    scale: 'noscale',
    salign: 'tl',
    letterbox: 'off',
    quality: 'high',
    autoplay: 'on',
    unmuteOverlay: 'hidden',
    splashScreen: false,
    contextMenu: 'off',   // el clic derecho lo gestiona la página
    openUrlMode: 'confirm',
    warnOnUnsupportedContent: false,
    polyfills: false,     // el reproductor se crea más abajo, a mano
    logLevel: 'warn',

    // Opciones del Ruffle de este repositorio; el oficial las ignora.
    scaleToDevicePixelRatio: !PIXEL_REAL,
    frameSkipLevel: ARREGLO_TIRONES ? 2 : 1,
    jsonShortcut: LECTOR_RAPIDO ? 1 : 0,
    pointDraw: PIXEL_EN_CPU ? 1 : 0,
    deviceFontRenderer: TEXTO_DEL_SISTEMA ? 'canvas-sized' : 'embedded',
    // Las fuentes por defecto de Flash en Windows; Noto Sans (la de Ruffle) queda de reserva.
    defaultFonts: TEXTO_DEL_SISTEMA
      ? { sans: ['Arial', 'Noto Sans'], serif: ['Times New Roman', 'Noto Sans'],
          typewriter: ['Courier New', 'Noto Sans'] }
      : {},
    // Las letras de Windows van a píxel real. Si el juego se amplía con la página en una
    // pantalla que no está al 100 %, sus anchos no casan y se dejan las del navegador.
    glyphServer: TEXTO_DE_WINDOWS && (PIXEL_REAL || window.devicePixelRatio === 1)
      ? PUENTE.replace(/^ws/, 'http') + '/glifos/g' + grosor
      : ''
  };

  // En Chrome, Brave y Edge la página necesita permiso para hablar con programas del PC.
  var PERMISO = 'En el icono a la izquierda de la dirección > Configuración del sitio, pon ' +
    '«Aplicaciones en el dispositivo» (Apps on device) en Permitir y recarga. No es el de «Red local».';
  var fuentes = (RUFFLE_LOCAL ? [RUFFLE_LOCAL] : []).concat([RUFFLE_OFICIAL]);
  cargarRuffle(0);

  function cargarRuffle(i) {
    var s = document.createElement('script');
    s.src = fuentes[i];
    // Sin el permiso el navegador retiene la petición: ni carga ni falla. Se avisa a los 8 s.
    var quitarAviso = null;
    var reloj = setTimeout(function () {
      quitarAviso = mostrarError('Ruffle no llega desde ' + fuentes[i] +
        ': el navegador retiene la petición a la espera de permiso. ' + PERMISO, true);
    }, 8000);
    s.onload = function () {
      clearTimeout(reloj);
      if (quitarAviso) quitarAviso();
      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', crear);
      } else {
        crear();
      }
    };
    s.onerror = function () {
      clearTimeout(reloj);
      if (quitarAviso) quitarAviso();
      s.remove();
      if (i + 1 < fuentes.length) {
        console.warn('[Cristala Ruffle] No hay Ruffle en ' + fuentes[i] + '; se usa ' + fuentes[i + 1]);
        cargarRuffle(i + 1);
      } else {
        mostrarError('No se pudo cargar Ruffle desde ' + fuentes[i]);
      }
    };
    (document.head || document.documentElement).appendChild(s);
  }

  function crear() {
    var cont = document.getElementById('flashcontent');
    if (!cont) {
      mostrarError('No encuentro el contenedor del juego (#flashcontent).');
      return;
    }
    // La página mete el juego en una tabla centrada: se quita para ocupar toda la ventana.
    var estilo = document.createElement('style');
    estilo.textContent =
      'html,body{margin:0;height:100%;overflow:hidden;background:#000}' +
      '#flashcontent{position:fixed;inset:0}' +
      '#customRightClick{width:100%;height:100%;display:block}';
    document.head.appendChild(estilo);
    document.body.appendChild(cont);
    var tablas = document.querySelectorAll('body > table');
    for (var i = 0; i < tablas.length; i++) tablas[i].remove();
    cont.innerHTML = '';

    // Sin puente el juego se quedaría en «Conectando con el servidor...» sin decir por qué.
    comprobarPuente(function (ok, motivo) {
      if (ok) {
        arrancarJuego(cont);
      } else {
        mostrarError(motivo, true);
      }
    });
  }

  function comprobarPuente(listo) {
    var hecho = false;
    var fin = function (ok, motivo) {
      if (!hecho) { hecho = true; listo(ok, motivo); }
    };
    var t0 = Date.now();
    var ws;
    try {
      ws = new WebSocket(PUENTE + '/ping', 'binary');
    } catch (e) {
      fin(false, 'El navegador no deja abrir la conexión con el puente (' + e + ').');
      return;
    }
    ws.onopen = function () { ws.close(); fin(true); };
    ws.onerror = function () {
      // Un fallo inmediato es el navegador bloqueando; si tarda, es que el puente no contesta.
      fin(false, Date.now() - t0 < 50
        ? 'El navegador bloqueó la conexión con el puente. ' + PERMISO
        : 'No hay respuesta del puente en ' + PUENTE + '. Ábrelo y recarga.');
    };
    setTimeout(function () {
      fin(false, 'El puente no responde en ' + PUENTE + '. Ábrelo y recarga.');
    }, 5000);
  }

  function arrancarJuego(cont) {
    var player = window.RufflePlayer.newest().createPlayer();
    // El id del objeto Flash original: la página llama a su función rightClick().
    player.id = 'customRightClick';
    cont.appendChild(player);
    // player.ruffle() es la API actual; antes load() estaba en el propio elemento.
    (typeof player.ruffle === 'function' ? player.ruffle() : player).load({
      url: '/bin/WebLaucher.swf',
      parameters: flashvars,
      allowScriptAccess: true
    }).catch(function (e) {
      mostrarError('Ruffle no pudo cargar el juego: ' + e);
    });
  }

  // Pone un aviso rojo arriba. Devuelve una función que lo quita.
  function mostrarError(texto, conReintento) {
    console.error('[Cristala Ruffle] ' + texto);
    var d = null, quitado = false;
    var poner = function () {
      if (quitado) return;
      d = document.createElement('div');
      d.textContent = 'Cristala Ruffle: ' + texto + ' ';
      d.style.cssText = 'position:fixed;top:0;left:0;right:0;padding:10px;background:#a00;color:#fff;' +
                        'font:14px sans-serif;z-index:2147483647';
      if (conReintento) {
        var b = document.createElement('button');
        b.textContent = 'Reintentar';
        b.style.cssText = 'margin-left:8px;font:inherit;cursor:pointer';
        b.onclick = function () { location.reload(); };
        d.appendChild(b);
      }
      document.body.appendChild(d);
    };
    if (document.body) poner(); else document.addEventListener('DOMContentLoaded', poner);
    return function () { quitado = true; if (d) d.remove(); };
  }
})();
