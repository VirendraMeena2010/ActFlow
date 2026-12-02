import { describe, it, expect, beforeEach } from 'vitest'
import { getToken, setToken, clearToken } from './authClient'

describe('token storage', () => {
  beforeEach(() => { localStorage.clear() })
  it('stores and clears token via shared auth client exports', () => {
    setToken('abc')
    expect(getToken()).toBe('abc')
    clearToken()
    expect(getToken()).toBeNull()
  })
})