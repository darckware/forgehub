# ForgeHub para Android

O aplicativo abre o ForgeHub em um Android System WebView, sem a barra de endereço do navegador. O login e os dados continuam no serviço ForgeHub por HTTPS. A variante Preview usa a mesma instância pública e um identificador separado (`net.darckware.forgehub.preview`).

## Compilar

Requisitos: JDK 17 ou superior, Android SDK 35 e Build Tools 35.0.0. A imagem `coreti-android-builder:sdk35` do projeto CoreTI também fornece esse ambiente.

```bash
cd android
./gradlew :app:assembleDebug :app:assembleRelease
```

`app/build/outputs/apk/debug/app-debug.apk` permite avaliar o app no Android. A variante release gera `app/build/outputs/apk/release/app-release-unsigned.apk` para o pacote `net.darckware.forgehub`.

## Publicar o APK

Alinhe e assine a variante release com a chave de assinatura do ForgeHub e verifique com `apksigner verify --print-certs`. Proteja a chave e use o mesmo certificado para as atualizações desse pacote. A versão Preview e sua assinatura de debug são para avaliação.

Coloque o APK release verificado em `frontend/public/downloads/forgehub.apk` no contexto do build do frontend. O Dockerfile habilita o botão **Baixar APK Android** quando esse arquivo está presente. O botão aparece no Android junto ao PWA. O APK assinado e a chave de assinatura são artefatos fora do Git.

No dispositivo de avaliação, confira a abertura pelo ícone, login com reCAPTCHA, teclado, terminal e seleção de anexos antes de distribuir.
