# Cambios a Ruffle

`ruffle-cristala.patch` contiene los cambios del Ruffle que hay en la carpeta `ruffle`. Se aplica
sobre el commit `f85bd4fecca371181d70d6f1fa2451689e322d8e` de
[ruffle-rs/ruffle](https://github.com/ruffle-rs/ruffle).

Para compilarlo hace falta lo mismo que para la versión web de Ruffle (Rust con el destino
`wasm32-unknown-unknown`, Node, `wasm-bindgen-cli` y `wasm-opt`; está explicado en
`web/README.md` de su repositorio).

    git clone https://github.com/ruffle-rs/ruffle
    cd ruffle
    git checkout f85bd4fecca371181d70d6f1fa2451689e322d8e
    git apply ../ruffle-cristala.patch
    cd web
    npm install
    npm run build

El resultado queda en `web/packages/selfhosted/dist`. De ahí se copian `ruffle.js` y
`ruffle_web_bg.*.wasm` a la carpeta `ruffle`, quitando el `.wasm` anterior.

Las opciones nuevas (`frameSkipLevel`, `jsonShortcut`, `pointDraw`, `glyphServer`, el valor
`canvas-sized` de `deviceFontRenderer` y `scaleToDevicePixelRatio`) están documentadas en
`web/packages/core/src/public/config/load-options.ts`.
