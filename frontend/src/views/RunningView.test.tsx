import { describe, expect, it } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { RunningView } from './RunningView'
import {
  FIXTURE_CARBON_LIVE,
  FIXTURE_CARBON_STALE,
  buildProgressForElapsed,
} from '../mocks/fixtures'
import type { RunningResponse } from '../api/contract'

function runningWith(
  carbon: RunningResponse['carbon'],
  progress: RunningResponse['progress'],
): RunningResponse {
  return {
    error_code: 'PIPELINE_RUNNING',
    message: 'Pipeline still running',
    carbon,
    progress,
  }
}

describe('<RunningView>', () => {
  it('shows the "Starting pipeline…" fallback when both progress and carbon are null', () => {
    render(<RunningView elapsedSeconds={1} running={runningWith(null, null)} />)
    expect(screen.getByText(/starting pipeline/i)).toBeInTheDocument()
    // No region header anywhere.
    expect(screen.queryByText(/us-west-2/i)).not.toBeInTheDocument()
  })

  it('also shows the fallback when the entire running payload is null (pre-poll)', () => {
    render(<RunningView elapsedSeconds={0} running={null} />)
    expect(screen.getByText(/starting pipeline/i)).toBeInTheDocument()
  })

  it('State A: renders the prominent routing card when carbon present + progress null', () => {
    render(
      <RunningView
        elapsedSeconds={1}
        running={runningWith(FIXTURE_CARBON_STALE, null)}
      />,
    )
    // Routing line: region + parenthesized short zone.
    expect(screen.getByText(/us-west-2/i)).toBeInTheDocument()
    expect(screen.getByText(/BPAT/)).toBeInTheDocument()
    // Intensity with cached-estimate annotation.
    expect(screen.getByText('180')).toBeInTheDocument()
    expect(screen.getByText(/cached estimate/i)).toBeInTheDocument()
    // No step list yet (progress null).
    expect(screen.queryByTestId('step-row-translate')).not.toBeInTheDocument()
  })

  it('State A: omits "cached estimate" when carbon_data_stale is false (subtask-16 live shape)', () => {
    render(
      <RunningView
        elapsedSeconds={1}
        running={runningWith(FIXTURE_CARBON_LIVE, null)}
      />,
    )
    expect(screen.getByText('152')).toBeInTheDocument()
    expect(screen.queryByText(/cached estimate/i)).not.toBeInTheDocument()
  })

  it('State B: renders all 6 step rows with the right icons once progress arrives', () => {
    // Mid-pipeline snapshot: translate complete, mesh complete, solve running.
    const progress = buildProgressForElapsed(12)!
    render(
      <RunningView
        elapsedSeconds={12}
        running={runningWith(FIXTURE_CARBON_STALE, progress)}
      />,
    )

    const names = ['translate', 'mesh', 'solve', 'render', 'assess', 'report']
    for (const n of names) {
      expect(screen.getByTestId(`step-row-${n}`)).toBeInTheDocument()
    }

    expect(screen.getByTestId('step-row-translate')).toHaveAttribute(
      'data-status',
      'complete',
    )
    expect(screen.getByTestId('step-row-mesh')).toHaveAttribute(
      'data-status',
      'complete',
    )
    expect(screen.getByTestId('step-row-solve')).toHaveAttribute(
      'data-status',
      'running',
    )
    expect(screen.getByTestId('step-row-render')).toHaveAttribute(
      'data-status',
      'pending',
    )

    // Icon affordances for each status are accessible.
    const translateRow = screen.getByTestId('step-row-translate')
    expect(within(translateRow).getByLabelText('complete')).toBeInTheDocument()
    const solveRow = screen.getByTestId('step-row-solve')
    expect(within(solveRow).getByLabelText('running')).toBeInTheDocument()
    const renderRow = screen.getByTestId('step-row-render')
    expect(within(renderRow).getByLabelText('pending')).toBeInTheDocument()
  })

  it('State B: collapses the routing block to a tight header bar', () => {
    const progress = buildProgressForElapsed(12)!
    render(
      <RunningView
        elapsedSeconds={12}
        running={runningWith(FIXTURE_CARBON_STALE, progress)}
      />,
    )
    // Routing values still visible, just in the collapsed (single-line) form
    // — the intensity number, the unit segment, and the cached-estimate
    // annotation all live together in one <p>.
    expect(screen.getByText(/180 gCO₂\/kWh/)).toBeInTheDocument()
    expect(screen.getByText(/cached estimate/i)).toBeInTheDocument()
    // The step list is what dominates State B; the routing line is now
    // narrower. Sanity-check both are present.
    expect(screen.getByTestId('step-row-translate')).toBeInTheDocument()
  })

  it('State B failure: renders failed icon + remaining pending rows', () => {
    // Hand-rolled progress: translate complete, mesh failed, others pending.
    const progress: RunningResponse['progress'] = {
      current_step: 'mesh',
      step_index: 1,
      step_count: 6,
      steps: [
        {
          name: 'translate',
          status: 'complete',
          started_at: '2026-05-17T05:00:00Z',
          completed_at: '2026-05-17T05:00:05Z',
          duration_s: 5,
        },
        {
          name: 'mesh',
          status: 'failed',
          started_at: '2026-05-17T05:00:05Z',
          completed_at: '2026-05-17T05:00:08Z',
          duration_s: 3,
        },
        {
          name: 'solve',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
        {
          name: 'render',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
        {
          name: 'assess',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
        {
          name: 'report',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
      ],
    }
    render(
      <RunningView
        elapsedSeconds={8}
        running={runningWith(FIXTURE_CARBON_STALE, progress)}
      />,
    )
    const meshRow = screen.getByTestId('step-row-mesh')
    expect(meshRow).toHaveAttribute('data-status', 'failed')
    expect(within(meshRow).getByLabelText('failed')).toBeInTheDocument()
    expect(within(meshRow).getByText(/3 s \(failed\)/)).toBeInTheDocument()
  })

  it('surfaces the soft warning after 180s elapsed', () => {
    render(
      <RunningView
        elapsedSeconds={181}
        running={runningWith(FIXTURE_CARBON_STALE, null)}
      />,
    )
    expect(
      screen.getByText(/normally finishes in about 2 minutes/i),
    ).toBeInTheDocument()
  })

  it('does NOT surface the soft warning before 180s elapsed', () => {
    render(
      <RunningView
        elapsedSeconds={60}
        running={runningWith(FIXTURE_CARBON_STALE, null)}
      />,
    )
    expect(
      screen.queryByText(/normally finishes in about 2 minutes/i),
    ).not.toBeInTheDocument()
  })

  it('drives the soft warning off the first step started_at when available', () => {
    // started_at is 200s ago; elapsedSeconds (FE local) is only 5s. The
    // warning should still fire because the backend's clock says we're
    // past the threshold.
    const nowIso = new Date(Date.now() - 200 * 1000).toISOString()
    const progress: RunningResponse['progress'] = {
      current_step: 'solve',
      step_index: 2,
      step_count: 6,
      steps: [
        {
          name: 'translate',
          status: 'complete',
          started_at: nowIso,
          completed_at: new Date(Date.now() - 170 * 1000).toISOString(),
          duration_s: 30,
        },
        {
          name: 'mesh',
          status: 'complete',
          started_at: new Date(Date.now() - 170 * 1000).toISOString(),
          completed_at: new Date(Date.now() - 140 * 1000).toISOString(),
          duration_s: 30,
        },
        {
          name: 'solve',
          status: 'running',
          started_at: new Date(Date.now() - 140 * 1000).toISOString(),
          completed_at: null,
          duration_s: null,
        },
        {
          name: 'render',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
        {
          name: 'assess',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
        {
          name: 'report',
          status: 'pending',
          started_at: null,
          completed_at: null,
          duration_s: null,
        },
      ],
    }
    render(
      <RunningView
        elapsedSeconds={5}
        running={runningWith(FIXTURE_CARBON_STALE, progress)}
      />,
    )
    expect(
      screen.getByText(/normally finishes in about 2 minutes/i),
    ).toBeInTheDocument()
  })
})

