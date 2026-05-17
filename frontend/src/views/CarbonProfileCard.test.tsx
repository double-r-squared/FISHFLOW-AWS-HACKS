import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { CarbonProfileCard } from './CarbonProfileCard'
import {
  FIXTURE_CARBON_LIVE,
  FIXTURE_CARBON_MIXED,
  FIXTURE_CARBON_STALE,
  FIXTURE_NOT_FISH_FRIENDLY,
  mergeCarbonIntoResult,
} from '../mocks/fixtures'
import type { RequestResult } from '../api/contract'

function withCarbon(
  carbon: typeof FIXTURE_CARBON_LIVE,
): RequestResult {
  return mergeCarbonIntoResult(FIXTURE_NOT_FISH_FRIENDLY, carbon)
}

describe('<CarbonProfileCard>', () => {
  it('renders the prominent intensity, both pills, and a populated stacked bar in live mode', () => {
    render(<CarbonProfileCard result={withCarbon(FIXTURE_CARBON_LIVE)} />)
    // Intensity number is the most prominent fact on the card.
    expect(screen.getByText('152')).toBeInTheDocument()
    expect(screen.getByText('gCO₂/kWh')).toBeInTheDocument()
    // Both semantically-distinct pills render (nuclear is fossil-free but
    // not renewable, so both numbers are meaningful and we surface both).
    expect(screen.getByText(/85%/)).toBeInTheDocument() // renewable 84.5 → 85%
    expect(screen.getByText(/90%/)).toBeInTheDocument() // fossil-free 90.1 → 90%
    expect(screen.getByText(/renewable/)).toBeInTheDocument()
    expect(screen.getByText(/fossil-free/)).toBeInTheDocument()
    // Stacked bar exposes an accessible label listing each visible source.
    const bar = screen.getByRole('img', { name: /power source breakdown/i })
    expect(bar).toBeInTheDocument()
    expect(bar.getAttribute('aria-label')).toMatch(/Hydro 68%/)
    expect(bar.getAttribute('aria-label')).toMatch(/Wind 13%/)
  })

  it('renders the stale banner, dims intensity, and hides the bar in stale mode', () => {
    render(<CarbonProfileCard result={withCarbon(FIXTURE_CARBON_STALE)} />)
    // Two stale affordances: the corner chip and the inline banner alert.
    expect(screen.getAllByText(/cached estimate/i).length).toBeGreaterThan(0)
    expect(screen.getByRole('alert')).toBeInTheDocument()
    // Bar hidden — never fake a breakdown when the backend told us it
    // couldn't reach ElectricityMap.
    expect(
      screen.queryByRole('img', { name: /power source breakdown/i }),
    ).not.toBeInTheDocument()
    // Renewable / fossil-free pills also hidden because the fallback
    // shape has them null.
    expect(screen.queryByText(/renewable/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/fossil-free/i)).not.toBeInTheDocument()
  })

  it('hides renewable + fossil-free pills when null but renders the bar (mixed shape)', () => {
    render(<CarbonProfileCard result={withCarbon(FIXTURE_CARBON_MIXED)} />)
    // Breakdown still renders.
    expect(
      screen.getByRole('img', { name: /power source breakdown/i }),
    ).toBeInTheDocument()
    // Intensity still prominent.
    expect(screen.getByText('168')).toBeInTheDocument()
    // Pills hidden because renewable_pct + fossil_free_pct are null.
    expect(screen.queryByText(/renewable/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/fossil-free/i)).not.toBeInTheDocument()
  })

  it('renders relative freshness derived from carbon_data_datetime', () => {
    // 17 minutes before "now" — round down to "17 min ago".
    const dt = new Date(Date.now() - 17 * 60 * 1000).toISOString()
    const result = withCarbon({ ...FIXTURE_CARBON_LIVE, carbon_data_datetime: dt })
    render(<CarbonProfileCard result={result} />)
    expect(screen.getByText(/Updated 17 min ago/i)).toBeInTheDocument()
  })

  it('falls back to "hr ago" for older datetimes', () => {
    const dt = new Date(Date.now() - 3 * 60 * 60 * 1000).toISOString()
    const result = withCarbon({ ...FIXTURE_CARBON_LIVE, carbon_data_datetime: dt })
    render(<CarbonProfileCard result={result} />)
    expect(screen.getByText(/Updated 3 hr ago/i)).toBeInTheDocument()
  })

  it('renders the "Imports / not measured" segment when breakdown sums below 100', () => {
    const partialBreakdown = {
      hydro: 40,
      wind: 10,
      gas: 5,
      // 55% known — 45% imports/not-measured
    }
    const result = withCarbon({
      ...FIXTURE_CARBON_LIVE,
      power_breakdown: partialBreakdown,
    })
    render(<CarbonProfileCard result={result} />)
    expect(screen.getByText(/imports \/ not measured/i)).toBeInTheDocument()
    // 45% remainder
    const legend = screen.getByText(/imports \/ not measured/i).closest('li')!
    expect(within(legend).getByText('45%')).toBeInTheDocument()
  })

  it('collapses more than 5 sources into an Other bucket', () => {
    const manySources = {
      hydro: 40,
      gas: 20,
      wind: 15,
      nuclear: 10,
      biomass: 5,
      coal: 4,
      oil: 3,
      solar: 2,
      geothermal: 1,
    }
    const result = withCarbon({
      ...FIXTURE_CARBON_LIVE,
      power_breakdown: manySources,
    })
    render(<CarbonProfileCard result={result} />)
    // First 5 by percent: hydro, gas, wind, nuclear, biomass
    expect(screen.getByText('Hydro')).toBeInTheDocument()
    expect(screen.getByText('Gas')).toBeInTheDocument()
    expect(screen.getByText('Wind')).toBeInTheDocument()
    expect(screen.getByText('Nuclear')).toBeInTheDocument()
    expect(screen.getByText('Biomass')).toBeInTheDocument()
    // Tail rolled up into Other (coal+oil+solar+geothermal = 10%)
    expect(screen.getByText('Other')).toBeInTheDocument()
  })

  it('attributes data to Electricity Maps with a clickable link', () => {
    render(<CarbonProfileCard result={withCarbon(FIXTURE_CARBON_LIVE)} />)
    const attribution = screen.getByRole('link', { name: /electricity maps/i })
    expect(attribution).toHaveAttribute('href', 'https://www.electricitymaps.com/')
    expect(attribution).toHaveAttribute('target', '_blank')
    expect(attribution).toHaveAttribute('rel', expect.stringContaining('noopener'))
  })
})
