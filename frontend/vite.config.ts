/// <reference types="vitest/config" />
import path from 'node:path'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'
import type { Plugin } from 'vite'

const APPS = ['full', 'nse', 'bullion'] as const
const SRC = path.resolve(import.meta.dirname, 'src')

/**
 * The app whose page this builds (E77.9b): `TRADEDISHA_APP` from the environment, else the
 * repo's `.env` (as the backend reads it), else the full app.
 */
function chosenApp(mode: string): string {
  const fromEnv = loadEnv(mode, path.resolve(import.meta.dirname, '..'), 'TRADEDISHA_')
  const app = process.env.TRADEDISHA_APP ?? fromEnv.TRADEDISHA_APP ?? 'full'
  if (!(APPS as readonly string[]).includes(app)) {
    throw new Error(`TRADEDISHA_APP=${app}: the page is built for ${APPS.join(', ')}`)
  }
  return app
}

/**
 * Fails the build when a module or connector the app does not list is in the bundle
 * (tdv2 "Frontend"). The folders allowed are those `src/apps/<app>.ts` imports itself, so
 * the app's list is written once.
 */
function flavourGuard(appFile: string): Plugin {
  const part = /\/src\/(modules|connectors)\/([^/]+)\//
  const folder = (id: string): string | null => {
    const m = part.exec(id.split(path.sep).join('/'))
    return m ? `${m[1] ?? ''}/${m[2] ?? ''}` : null
  }
  return {
    name: 'flavour-guard',
    apply: 'build',
    generateBundle() {
      const app = this.getModuleInfo(appFile)
      if (!app) this.error(`flavourGuard: ${appFile} is not in the bundle`)
      const allowed = new Set(app.importedIds.map(folder).filter((f) => f !== null))
      const leaks = [...this.getModuleIds()].filter((id) => {
        const f = folder(id)
        return f !== null && !allowed.has(f)
      })
      if (leaks.length > 0) {
        const files = leaks.map((id) => path.relative(SRC, id)).join(', ')
        this.error(`flavourGuard: not part of ${path.basename(appFile)}: ${files}`)
      }
    },
  }
}

export default defineConfig(({ mode }) => {
  const appFile = path.join(SRC, 'apps', `${chosenApp(mode)}.ts`)
  return {
    plugins: [react(), tailwindcss(), flavourGuard(appFile)],
    resolve: { alias: { '@app/modules': appFile } },
    build: {
      rolldownOptions: {
        output: {
          // Libraries apart from the app's own code: no file over the 500 kB warning, and the
          // browser keeps the library files cached when only the app changes.
          codeSplitting: {
            groups: [
              {
                debugName: 'libraries', // a label for the bundler's timing report only
                name: (id) => {
                  if (!id.includes('node_modules')) return null
                  return /lightweight-charts|fancy-canvas/.test(id) ? 'charts' : 'vendor'
                },
              },
            ],
          },
        },
      },
    },
    server: {
      port: 5173,
      // the app list test reads the backend's app declarations (src/apps/apps.test.ts)
      ...(process.env.VITEST
        ? {
            fs: {
              allow: [import.meta.dirname, path.resolve(import.meta.dirname, '../backend/apps')],
            },
          }
        : {}),
      proxy: {
        '/api': 'http://127.0.0.1:8000',
        '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
      },
    },
    test: {
      environment: 'jsdom',
      globals: true,
      setupFiles: ['./vitest.setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
    },
  }
})
