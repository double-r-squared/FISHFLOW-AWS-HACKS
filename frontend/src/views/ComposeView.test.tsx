import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { ComposeView } from './ComposeView'

describe('<ComposeView>', () => {
  function setup() {
    const onSubmit = vi.fn()
    render(<ComposeView onSubmit={onSubmit} />)
    return { onSubmit }
  }

  it('keeps Submit disabled until an STL file is picked', () => {
    setup()
    const submit = screen.getByRole('button', { name: /run the eval/i })
    // Defaults populate user-parameters; the missing piece is the STL file.
    expect(submit).toBeDisabled()
  })

  it('enables Submit once required fields are valid and STL is picked', () => {
    const { onSubmit } = setup()
    const file = new File(['solid mesh'], 'sketch.stl', {
      type: 'application/sla',
    })
    fireEvent.change(screen.getByLabelText(/fishway stl/i), {
      target: { files: [file] },
    })
    const submit = screen.getByRole('button', { name: /run the eval/i })
    expect(submit).toBeEnabled()
    fireEvent.click(submit)
    expect(onSubmit).toHaveBeenCalledTimes(1)
    expect(onSubmit.mock.calls[0][0].stl.name).toBe('sketch.stl')
  })

  it('surfaces the scaffold-state caveat when picking a scaffold species', () => {
    setup()
    fireEvent.change(screen.getByLabelText(/species/i), {
      target: { value: 'bull_trout' },
    })
    expect(
      screen.getByText(/screening-only species/i),
    ).toBeInTheDocument()
  })
})
