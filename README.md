# Cristala con Ruffle

Cristala (gamesow) es un juego de Flash, y para jugarlo hoy hace falta un navegador viejo con
Flash Player, sin parches de seguridad desde hace años. Esto permite jugarlo en un navegador
actual: [Ruffle](https://ruffle.rs) hace de Flash y un programa pequeño en tu PC le da al juego
la conexión que el navegador no puede darle.

El cliente es el oficial, sin tocar, y la cuenta y el inicio de sesión son los de siempre.
No tiene relación con gamesow ni con el proyecto Ruffle.

## Qué hace falta

- Windows 10 u 11.
- Chrome, Brave o Edge al día. Donde más se ha probado es en Brave.
- [Python](https://www.python.org/downloads/) 3.8 o posterior. Al instalarlo, marca
  «Add python.exe to PATH».
- [Tampermonkey](https://www.tampermonkey.net/) en el navegador.

## Instalación

1. Descarga este repositorio (botón **Code > Download ZIP**) y descomprímelo donde quieras.
2. Abre el panel de Tampermonkey, crea un script nuevo, borra lo que trae y pega el contenido
   de `script/cristala-ruffle.user.js`. Guarda.
3. En Chrome y derivados Tampermonkey necesita que actives «Permitir scripts de usuario» (o el
   modo de desarrollador) en la página de extensiones. Si no, el script no se ejecuta.

## Jugar

1. Abre `iniciar_puente.bat` y deja esa ventana abierta mientras juegas.
2. Entra en gamesow como siempre y elige servidor. El juego se abre a ventana completa.
3. La primera vez el navegador pregunta si la página puede conectar con aplicaciones de tu
   dispositivo. Dile que sí. Si eliges «solo esta vez», volverá a preguntar y mientras tanto el
   juego no carga: mejor déjalo en **Permitir** desde el icono que hay a la izquierda de la
   dirección > Configuración del sitio > **Aplicaciones en el dispositivo**. No es el permiso de
   «Red local».

Para cerrar, cierra la pestaña y la ventana del puente.

## Ajustes

Están al principio del script, con su explicación. Los que más se tocan:

| Ajuste | Para qué |
| --- | --- |
| `GROSOR_LETRAS` | Grosor del texto, de 0 a 100. Si cuesta leer, súbelo; si se ve gordo, bájalo. |
| `PIXEL_REAL` | `true`: imagen nítida, y más pequeña si Windows está al 125 % o más. `false`: tamaño normal, algo borrosa. |
| `TEXTO_DE_WINDOWS` | `false` si prefieres las letras suavizadas del navegador. |

Después de cambiar algo, guarda el script y recarga el juego.

## Si algo falla

**Sale el recuadro gris de «Adobe Flash Player is no longer supported».** Si a los ocho
segundos aparece un aviso rojo, falta el permiso de «Aplicaciones en el dispositivo». Si no
aparece nada, el script no se está ejecutando: mira el paso 3 de la instalación.

**Aviso rojo: el puente no responde.** La ventana del puente no está abierta. Ábrela y pulsa
Reintentar.

**Se queda en «Conectando con el servidor...».** Recarga la página. El servidor de login a
veces no contesta; el puente lo reintenta solo, pero no siempre basta.

**El texto sale con otra letra.** El juego usa Arial, SimSun y MS PGothic. Las dos últimas
vienen con Windows como características opcionales: Configuración > Aplicaciones >
Características opcionales > fuentes complementarias de chino simplificado y de japonés.

**No conecta con el mundo.** El script supone que el servidor `S165` está en
`s165-mssp.gamesow.com:999`, y así con todos. Si el tuyo usa otro puerto, cámbialo en
`PUERTO_MUNDO`. En la ventana del puente se ve a qué intenta conectar y qué pasa.

## Fallos conocidos

- El tabulador no pasa de un campo a otro en la pantalla de entrada.
- Si cambias el tamaño de la ventana con el juego abierto, las zonas de clic se pueden
  descolocar. Se arregla recargando.
- No todo el juego está probado. Si algo se ve o se comporta distinto que con Flash, abre una
  incidencia con una captura.

## Cómo funciona

**El script** sustituye el Flash de la página por Ruffle y le pasa los mismos parámetros que
la página oficial. No envía nada a ningún sitio.

**El puente** (`puente/puente_cristala.py`) existe porque el juego habla con el servidor por
sockets TCP y un navegador solo puede abrir WebSocket. Copia los bytes de un lado a otro sin
mirarlos ni guardarlos. Escucha solo en `127.0.0.1`, solo atiende a las páginas del juego y
solo conecta con servidores de `gamesow.com`. Lo que apunta en `puente.log` son conexiones y
contadores de bytes. Son unas 600 líneas de Python sin dependencias; se pueden leer.

También sirve la carpeta `ruffle` y, en Windows, las letras de las fuentes del sistema ya
dibujadas (`puente/glifos_windows.py`). Flash dejaba que Windows dibujara el texto, ajustado al
píxel; un navegador solo sabe suavizarlo y a 12 px queda borroso.

**Ruffle** es una versión modificada. Con la oficial el juego arranca, pero tarda mucho en
cargar y va a tirones. Los cambios:

- No recorre en cada fotograma los miles de clips parados que el juego deja en escena.
- Lee las tablas JSON del juego directamente, que era casi todo el tiempo de carga.
- Resuelve en CPU la consulta de un píxel que el juego hace sin parar al caminar.
- Comparte entre clips iguales la imagen de `cacheAsBitmap` y dibuja bien las ventanas de
  nueve zonas.
- Dibuja el texto con las fuentes del sistema, a su tamaño real.
- Un gestor de memoria más rápido para la versión web.

El código de esos cambios está en `parche/`, con las instrucciones para compilarlo.

## Licencia

El script y el puente, bajo licencia MIT (archivo `LICENSE`). Ruffle es de sus autores, bajo
MIT o Apache 2.0 (`ruffle/LICENSE_MIT.txt`, `ruffle/LICENSE_APACHE.txt`); lo mismo vale para el
parche.
