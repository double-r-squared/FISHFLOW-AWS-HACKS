import { describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { ResultView } from './ResultView'
import {
  FIXTURE_NOT_FISH_FRIENDLY,
  FIXTURE_SCAFFOLD_STATE,
} from '../mocks/fixtures'

describe('<ResultView>', () => {
  it('shows the screening-only banner when scaffold_state is true', () => {
    render(<ResultView result={FIXTURE_SCAFFOLD_STATE} onReset={vi.fn()} />)
    const banner = screen.getByRole('alert')
    expect(within(banner).getByText(/screening-only assessment/i)).toBeInTheDocument()
    expect(within(banner).getByText(/confidence capped at 0\.5/i)).toBeInTheDocument()
  })

  it('does NOT show the screening-only banner for a fully-audited species', () => {
    render(<ResultView result={FIXTURE_NOT_FISH_FRIENDLY} onReset={vi.fn()} />)
    expect(screen.queryByText(/screening-only assessment/i)).not.toBeInTheDocument()
  })

  it('renders the NOT_FISH_FRIENDLY verdict with a distinct (non-amber, non-green) heading', () => {
    render(<ResultView result={FIXTURE_NOT_FISH_FRIENDLY} onReset={vi.fn()} />)
    // The heading text is "Not fish-friendly" — proves we did NOT collapse
    // to a binary pass/fail bucket.
    expect(
      screen.getByRole('heading', { name: /not fish-friendly/i }),
    ).toBeInTheDocument()
  })

  it('renders the MARGINAL verdict label distinctly from the others', () => {
    render(<ResultView result={FIXTURE_SCAFFOLD_STATE} onReset={vi.fn()} />)
    // FIXTURE_SCAFFOLD_STATE is verdict=MARGINAL — the third biology state.
    expect(
      screen.getByRole('heading', { name: /^marginal$/i }),
    ).toBeInTheDocument()
  })

  it('places the CarbonProfileCard above the verdict banner (subtask 17)', () => {
    render(<ResultView result={FIXTURE_NOT_FISH_FRIENDLY} onReset={vi.fn()} />)
    // The carbon-card section is labelled by the "Run carbon profile" heading.
    const cardHeading = screen.getByRole('heading', {
      name: /run carbon profile/i,
    })
    const verdictHeading = screen.getByRole('heading', {
      name: /not fish-friendly/i,
    })
    // DOCUMENT_POSITION_FOLLOWING (4) means the verdict heading follows
    // the card heading in document order.
    expect(
      cardHeading.compareDocumentPosition(verdictHeading) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
  })
})
