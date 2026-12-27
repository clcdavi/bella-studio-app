# Bella Studio — app

React Native + Expo (SDK 58, Expo Router). Android, iOS y web desde el mismo código.

- Clientes: explorar salones (texto, categoría, cerca mío), perfil del salón, reservar, mis turnos.
- Dueños: pestaña **Mi salón**: perfil y contacto, fotos, qué ven los clientes, servicios, equipo y horarios, promos, agenda diaria (confirmar seña, realizado, ausente, cancelar).

## Correr

```bash
npm install
cp .env.example .env          # EXPO_PUBLIC_API_URL → API del backend
npx expo start                # escaneá el QR con Expo Go o abrí en web con "w"
```

En el celular, `EXPO_PUBLIC_API_URL` debe ser la IP de tu PC en la red (ej. `http://192.168.0.10:8000`).
Datos de demo: `cd ../backend && python -m app.seed` (usuario `demo@bellastudio.app` / `demo1234`).

## Calidad

```bash
npx tsc --noEmit && npx eslint src
```

## Compilar para Android e iOS

En la nube con [EAS](https://docs.expo.dev/eas/json/): no hace falta Xcode ni Android Studio. Perfiles en `eas.json`; las dos usan la API de producción.

Una sola vez, con una cuenta de Expo:

```bash
npx eas-cli@latest login
npx eas-cli@latest init       # agrega extra.eas.projectId a app.json: commitearlo
```

| Para qué | Comando | Necesita |
| --- | --- | --- |
| Android de prueba (APK con enlace) | `npx eas-cli@latest build -p android --profile preview` | Cuenta Expo |
| iPhone de prueba | `npx eas-cli@latest build -p ios --profile preview` | Apple Developer (USD 99/año) |
| Google Play | `npx eas-cli@latest build -p android --profile production` | Google Play (USD 25 único) para publicar |
| App Store / TestFlight | `npx eas-cli@latest build -p ios --profile production` | Apple Developer |

Se sube con `npx eas-cli@latest submit`. EAS numera las versiones solo.

El identificador `com.bellastudio.app` queda fijo al publicar por primera vez.

**Sin cuenta de Expo**: el workflow `android` de GitHub compila un APK de prueba (Actions → android → artefacto `bella-studio-prueba`). Va firmado con la clave de depuración: no sirve para Google Play.

**Permisos**: la app pide ubicación, fotos y notificaciones. iOS exige textos para cámara, micrófono, movimiento y Face ID porque las librerías los mencionan, aunque no se usen. En Android esos permisos están bloqueados en `app.json`.

## Notificaciones push

Requieren el `projectId` de arriba y una build instalada (no funcionan en Expo Go para Android ni en web). Android además necesita un proyecto de Firebase: `google-services.json` en `app.json` y la clave FCM V1 cargada con `npx eas-cli@latest credentials`.
