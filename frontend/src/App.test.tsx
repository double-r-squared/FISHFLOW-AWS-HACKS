import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import {
  resetMock,
  setMockFixture,
  setMockRunSeconds,
} from './mocks/server'

describe('<App> state machine', () => {
  beforeEach(() => {
    resetMock()
    setMockRunSeconds(0.1) // run finishes ~100ms after upload completes
    setMockFixture('not_fish_friendly')
  })
  afterEach(() => resetMock())

  it('walks compose → uploading → running → result against the mock backend', async () => {
    render(<App />)

    // Compose view loaded.
    expect(
      screen.getByRole('heading', { name: /new eval request/i }),
    ).toBeInTheDocument()

    // Provide an STL — the only required field not pre-populated.
    const file = new File(
      ['solid mesh ' + 'x'.repeat(5000)],
      'sketch.stl',
      { type: 'application/sla' },
    )
    fireEvent.change(screen.getByLabelText(/fishway stl/i), {
      target: { files: [file] },
    })

    fireEvent.click(screen.getByRole('button', { name: /run the eval/i }))

    // Eventually transitions all the way to result.
    await waitFor(
      () => {
        expect(
          screen.getByRole('heading', { name: /not fish-friendly/i }),
        ).toBeInTheDocument()
      },
      { timeout: 8000 },
    )

    // Result page also surfaces the carbon-profile card + the report panel.
    expect(
      screen.getByRole('heading', { name: /run carbon profile/i }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { name: /full report/i }),
    ).toBeInTheDocument()
  }, 10000)

  it('renders the credits footer when authenticated', () => {
    render(<App />)
    // USE_MOCK=true in the test env auto-authenticates, so the footer
    // should appear at first render on the compose screen.
    const footer = screen.getByRole('contentinfo')
    expect(footer).toHaveTextContent(/Built with help from: my mom/)
    expect(footer).toHaveTextContent(
      /NMFS-2023, USFWS-2024, Matica 2020, Bell 1991/,
    )
  })
})
