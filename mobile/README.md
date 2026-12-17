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

## Publicar en tiendas

Con EAS (`npx eas-cli@latest build -p android|ios`). Requiere cuenta Expo, Apple Developer (USD 99/año) y Google Play (USD 25 único).

## Notificaciones push

Requieren proyecto EAS: `npx eas-cli@latest init` (agrega `extra.eas.projectId` a `app.json`) y una build de desarrollo o producción (no funcionan en Expo Go para Android ni en web).
