import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'

// Unit tests for pure modules (lib/) and components (jsdom, per file). The `@/` alias matches tsconfig.json.
export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('.', import.meta.url)) } },
  test: {
    include: ['lib/**/*.test.ts', 'components/**/*.test.tsx'],
    environment: 'node',
    // Generous on purpose: component tests render a whole form in jsdom and
    // slowed past the 5 s default under load, failing without a real fault.
    testTimeout: 30_000,
    hookTimeout: 30_000,
    setupFiles: ['./vitest.setup.ts'],
  },
})
