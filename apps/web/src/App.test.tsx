import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from './App'
import { formatPaise } from './lib/money'

describe('RETAIVO frontend shell', () => {
  it('formats integer paise as Indian rupees', () => {
    expect(formatPaise(40000)).toContain('400')
  })

  it('does not preselect a language and persists a selection', () => {
    localStorage.clear()
    render(<App />)

    expect(screen.queryByRole('radio', { checked: true })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: 'Tamil' }))
    expect(screen.getByRole('radio', { name: 'Tamil' })).toBeChecked()
    expect(localStorage.getItem('retaivo.language')).toBe('ta')
  })
})
