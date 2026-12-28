import path from 'node:path'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'
import type { Plugin } from 'vite'
import { configDefaults } from 'vitest/config'

import { chosenApps } from './src/apps/choose.ts'

const SRC = path.resolve(import.meta.dirname, 'src')
const LIST_ID = 'virtual:app-list'

/**
 * The files of the apps whose page this builds, one or a list (`nse,bullion`):
 * `TRADEDISHA_APP` from the environment, else the repo's `.env` (as the backend reads it),
 * else the full app.
 */
function appFiles(mode: string): string[] {
  const fromEnv = loadEnv(mode, path.resolve(import.meta.dirname, '..'), 'TRADEDISHA_')
  const app = process.env.TRADEDISHA_APP ?? fromEnv.TRADEDISHA_APP ?? 'full'
  return chosenApps(app).map((name) => path.join(SRC, 'apps', `${name}.ts`))
}

/** The backend's port, for the dev server's proxy: the environment's, else the repo `.env`'s. */
function backendPort(mode: string): string {
  const fromEnv = loadEnv(mode, path.resolve(import.meta.dirname, '..'), 'TRADEDISHA_')
  return process.env.TRADEDISHA_BIND_PORT ?? fromEnv.TRADEDISHA_BIND_PORT ?? '8000'
}

/** What `@app/modules` is for a list of apps: a module that joins theirs (`src/apps/join.ts`). */
function appList(files: readonly string[]): Plugin {
  const resolved = `\0${LIST_ID}`
  return {
    name: 'app-list',
    resolveId: (id) => (id === LIST_ID ? resolved : null),
    load(id) {
      if (id !== resolved) return null
      return [
        `import { joinApps } from ${JSON.stringify(path.join(SRC, 'apps', 'join.ts'))}`,
        ...files.map((f, i) => `import { APP as A${String(i)} } from ${JSON.stringify(f)}`),
        `export const APP = joinApps([${files.map((_, i) => `A${String(i)}`).join(', ')}])`,
      ].join('\n')
    },
  }
}

/**
 * Fails the build when a module or connector the app does not list is in the bundle
 * (spec §11.4). The folders allowed are those `src/apps/<app>.ts` imports itself (each
 * listed app's), so an app's list is written once.
 */
function appGuard(files: readonly string[]): Plugin {
  const part = /\/src\/(modules|connectors)\/([^/]+)\//
  const folder = (id: string): string | null => {
    const m = part.exec(id.split(path.sep).join('/'))
    return m ? `${m[1] ?? ''}/${m[2] ?? ''}` : null
  }
  return {
    name: 'app-guard',
    apply: 'build',
    generateBundle() {
      const imported = files.flatMap((file) => {
        const app = this.getModuleInfo(file)
        if (!app) this.error(`appGuard: ${file} is not in the bundle`)
        return app.importedIds
      })
      const allowed = new Set(imported.map(folder).filter((f) => f !== null))
      const leaks = [...this.getModuleIds()].filter((id) => {
        const f = folder(id)
        return f !== null && !allowed.has(f)
      })
      if (leaks.length > 0) {
        const leaked = leaks.map((id) => path.relative(SRC, id)).join(', ')
        const apps = files.map((f) => path.basename(f)).join(', ')
        this.error(`appGuard: not part of ${apps}: ${leaked}`)
      }
    },
  }
}

export default defineConfig(({ mode }) => {
  const files = appFiles(mode)
  const backend = `127.0.0.1:${backendPort(mode)}`
  return {
    plugins: [react(), tailwindcss(), appList(files), appGuard(files)],
    resolve: { alias: { '@app/modules': files.length === 1 ? (files[0] ?? '') : LIST_ID } },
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
        '/api': `http://${backend}`,
        '/ws': { target: `ws://${backend}`, ws: true },
      },
    },
    test: {
      environment: 'jsdom',
      globals: true,
      setupFiles: ['./vitest.setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
      // `make test` runs the tests that import a changed file. These no test imports, or only as
      // text, so a change to one runs them all (the default pattern misses `vite.config.ts`)
      forceRerunTriggers: [
        ...configDefaults.forceRerunTriggers,
        '**/vite.config.ts',
        '**/vitest.setup.ts',
        '**/backend/apps/*/src/**',
      ],
    },
  }
})
