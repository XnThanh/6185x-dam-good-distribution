# Dam Good Distribution Web

The React/Vite frontend implements the welcome dashboard from the Figma design.

## Requirements

- Node.js 22+
- npm

## Run locally

From the repository root:

```bash
cd apps/web
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

The Degree Application sends requests through Vite's `/api` proxy; locally it targets
`http://localhost:8000` by default, and Docker Compose targets the `api` service.

## Build

```bash
npm run build
npm run preview
```

The production preview is served at [http://localhost:4173](http://localhost:4173).
