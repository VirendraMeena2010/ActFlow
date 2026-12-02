import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ErrorBoundary } from './ErrorBoundary'

describe('ErrorBoundary', () => {
  it('shows explicit recovery without claiming an action succeeded after a render failure', () => {
    const expectedError = vi.spyOn(console, 'error').mockImplementation(() => {})
    function BrokenView(): never { throw new Error('Synthetic render failure') }
    render(<ErrorBoundary><BrokenView /></ErrorBoundary>)
    expect(screen.getByRole('heading', { name: 'This view could not be displayed' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('No action is assumed to have succeeded')
    expect(screen.getByRole('button', { name: 'Reload ActFlow' })).toBeEnabled()
    expect(expectedError).toHaveBeenCalled()
    expectedError.mockRestore()
  })
})
