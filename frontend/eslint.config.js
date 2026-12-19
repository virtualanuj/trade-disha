import path from 'node:path'

import js from '@eslint/js'
import globals from 'globals'
import jsxA11y from 'eslint-plugin-jsx-a11y'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'

const SRC = path.resolve(import.meta.dirname, 'src')

/** where a file sits (tdv2 "Frontend"): core, a module, a connector, an app, or the entry */
function areaOf(file) {
  const rel = path.relative(SRC, file).split(path.sep)
  if (rel[0] === '..' || rel.length === 1) return { kind: 'entry', name: '' }
  if (rel[0] === 'modules' || rel[0] === 'connectors') return { kind: rel[0], name: rel[1] }
  if (rel[0] === 'apps') return { kind: 'apps', name: rel[1]?.replace(/\..*$/, '') ?? '' }
  return { kind: rel[0], name: '' }
}

/** the modules that are no market (`features` in the backend's app declarations) */
const FEATURES = ['trade']

const isTest = (file) =>
  /\.test\.[jt]sx?$/.test(file) || path.relative(SRC, file).startsWith('core/test/')

/**
 * Why `from` may not import `to`, or null (E77.9b). Core imports no module, connector or
 * app; a module imports core, macro and itself; a connector core and itself; an app and the
 * entry anything. Only the entry names `@app/modules`. Core's tests, and those of a feature
 * (`trade`, no market itself, so its figures need some), may use the full app's list and its
 * test support (`apps/full`, `apps/test`).
 */
function refusal(from, to, test) {
  const a = areaOf(from)
  const b = areaOf(to)
  if (a.kind === 'entry' || a.kind === 'apps') return null
  if (b.kind === 'core') return null
  const feature = a.kind === 'modules' && FEATURES.includes(a.name)
  if (test && (a.kind === 'core' || feature) && b.kind === 'apps') {
    if (b.name === 'full' || b.name === 'test') return null
  }
  if (a.kind === 'core') {
    return test
      ? 'a core test reaches a module only through the full app (apps/full, apps/test)'
      : 'core imports no module, connector or app'
  }
  if (a.kind === 'modules') {
    if (b.kind === 'modules' && (b.name === a.name || b.name === 'macro')) return null
    return `the ${a.name} module imports only core, macro and itself`
  }
  if (a.kind === 'connectors') {
    if (b.kind === 'connectors' && b.name === a.name) return null
    return `the ${a.name} connector imports only core and itself`
  }
  return null
}

/** The frontend's boundaries (tdv2 "Frontend"; type imports included), resolved by path. */
const boundaries = {
  rules: {
    folders: {
      meta: { type: 'problem', schema: [] },
      create(context) {
        const file = context.filename
        if (!file.startsWith(SRC)) return {}
        const test = isTest(file)
        const check = (node, spec) => {
          if (typeof spec !== 'string') return
          if (spec === '@app/modules') {
            if (areaOf(file).kind !== 'entry') {
              context.report({ node, message: 'only src/main.tsx picks the app (@app/modules)' })
            }
            return
          }
          if (!spec.startsWith('.')) return
          const why = refusal(file, path.resolve(path.dirname(file), spec), test)
          if (why) context.report({ node, message: `${spec}: ${why}` })
        }
        return {
          ImportDeclaration: (n) => check(n, n.source.value),
          ExportNamedDeclaration: (n) => n.source && check(n, n.source.value),
          ExportAllDeclaration: (n) => check(n, n.source.value),
          ImportExpression: (n) => n.source.type === 'Literal' && check(n, n.source.value),
          TSImportType: (n) => check(n, n.argument?.literal?.value ?? n.source?.value),
        }
      },
    },
  },
}

export default tseslint.config(
  { ignores: ['dist', 'coverage', 'node_modules'] },
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      ...tseslint.configs.strictTypeChecked,
      ...tseslint.configs.stylisticTypeChecked,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
      jsxA11y.flatConfigs.recommended,
    ],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: { boundaries },
    rules: {
      'boundaries/folders': 'error',
      '@typescript-eslint/no-explicit-any': 'error',
      '@typescript-eslint/explicit-function-return-type': 'off',
    },
  },
  {
    files: ['*.config.{js,ts}', 'vite.config.ts', 'vitest.setup.ts'],
    extends: [tseslint.configs.disableTypeChecked],
    languageOptions: { globals: globals.node },
  },
)
