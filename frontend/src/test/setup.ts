import '@testing-library/jest-dom/vitest'
import { afterEach, beforeEach, vi } from 'vitest'

beforeEach(() => {
  // Unit tests may use mocked fetch only, never a running API or external account.
  vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('Unmocked network requests are disabled in frontend unit tests.'))))
})
afterEach(() => vi.unstubAllGlobals())
