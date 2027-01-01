// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/lib/api/errors'
import { ID } from '@/lib/agent/strings'

const api = vi.hoisted(() => ({ draftMandate: vi.fn(), createMandate: vi.fn(), mandateAction: vi.fn(), getMandate: vi.fn() }))
const router = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('@/lib/api/agent', () => api)
vi.mock('next/navigation', () => ({ useRouter: () => router }))

import { MandateForm } from './mandate-form'

const T = ID.create
const DEADLINE = new Date(Date.now() + 3 * 86_400_000).toISOString()

function draft(budget: string) {
  return {
    fields: { species_id: 'species_tenggiri', target_kg: '50', max_price_per_kg: '85000', budget_total: budget,
              deadline: DEADLINE, allow_substitutes: false },
    missing: [], warnings: [],
  }
}

async function makeDraft() {
  fireEvent.change(screen.getByLabelText(T.instructionLabel), { target: { value: 'tenggiri 50 kg' } })
  fireEvent.click(screen.getByRole('button', { name: T.draft }))
  await screen.findByRole('button', { name: T.approve })
}

function approve() {
  fireEvent.click(screen.getByRole('button', { name: T.approve }))
}

beforeEach(() => {
  vi.resetAllMocks()
  render(<MandateForm />)
})
afterEach(cleanup)

describe('MandateForm', () => {
  it('approves the redrafted limits, not a draft saved before (finding 5)', async () => {
    api.draftMandate.mockResolvedValueOnce(draft('10000000')).mockResolvedValueOnce(draft('4000000'))
    api.createMandate.mockResolvedValueOnce({ id: 'm_old' }).mockResolvedValueOnce({ id: 'm_new' })
    api.mandateAction.mockRejectedValueOnce(new ApiError('server', 500)).mockResolvedValueOnce({})

    await makeDraft()
    approve()
    await screen.findByRole('alert')
    await makeDraft()
    approve()

    await waitFor(() => expect(api.mandateAction).toHaveBeenCalledTimes(2))
    expect(api.createMandate).toHaveBeenLastCalledWith(expect.objectContaining({ budget_total: '4000000' }))
    expect(api.mandateAction).toHaveBeenLastCalledWith('m_new', 'approve')
  })

  it.each([
    ['85.000,00', '85000'],
    ['Rp 85.000', '85000'],
    ['85000', '85000'],
  ])('reads the price %s as %s rupiah (finding 13)', async (typed, sent) => {
    api.draftMandate.mockResolvedValueOnce(draft('4000000'))
    api.createMandate.mockResolvedValueOnce({ id: 'm1' })
    api.mandateAction.mockResolvedValueOnce({})
    await makeDraft()
    fireEvent.change(screen.getByLabelText(T.maxPrice), { target: { value: typed } })
    approve()
    await waitFor(() => expect(api.createMandate).toHaveBeenCalled())
    expect(api.createMandate).toHaveBeenLastCalledWith(expect.objectContaining({ max_price_per_kg: sent }))
  })

  it.each([
    ['1.000', '1000'],
    ['12,5', '12.5'],
    ['1.250,5', '1250.5'],
  ])('reads %s kg as %s (finding 13)', async (typed, sent) => {
    api.draftMandate.mockResolvedValueOnce(draft('4000000'))
    api.createMandate.mockResolvedValueOnce({ id: 'm1' })
    api.mandateAction.mockResolvedValueOnce({})
    await makeDraft()
    fireEvent.change(screen.getByLabelText(T.targetKg), { target: { value: typed } })
    approve()
    await waitFor(() => expect(api.createMandate).toHaveBeenCalled())
    expect(api.createMandate).toHaveBeenLastCalledWith(expect.objectContaining({ target_kg: sent }))
  })

  it.each([
    [T.maxPrice, '85.000,50'],
    [T.maxPrice, '85,000'],
    [T.targetKg, '1,500'],
    [T.targetKg, '1.0.0'],
  ])('refuses %s written as %s instead of guessing (finding 13)', async (label, typed) => {
    api.draftMandate.mockResolvedValueOnce(draft('4000000'))
    await makeDraft()
    fireEvent.change(screen.getByLabelText(label), { target: { value: typed } })
    approve()
    await screen.findByText(T.errors.format)
    expect(api.createMandate).not.toHaveBeenCalled()
  })

  it('warns about a budget below the full cost, and still lets the buyer approve', async () => {
    api.draftMandate.mockResolvedValue({ ...draft('4000000'), warnings: ['Anggaran lebih kecil dari target dikali harga maksimal.'] })
    api.createMandate.mockResolvedValue({ id: 'm1' })
    api.mandateAction.mockResolvedValue({})
    await makeDraft()
    await waitFor(() => expect(screen.getAllByText(/Anggaran (kurang|lebih kecil)/)).toHaveLength(1))
    expect(screen.getByText(/Anggaran kurang Rp250\.000 dari perkiraan biaya penuh Rp4\.250\.000/)).toBeTruthy()
    approve()
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/agent/m1'))
  })

  it('keeps what was typed when switching to the form alone', async () => {
    fireEvent.change(screen.getByLabelText(T.targetKg), { target: { value: '12' } })
    fireEvent.click(screen.getByRole('button', { name: T.manual }))
    expect((screen.getByLabelText(T.targetKg) as HTMLInputElement).value).toBe('12')
    expect(screen.queryByLabelText(T.instructionLabel)).toBeNull()
  })

  it('says to wait or fill the form by hand when drafts are limited (finding 9)', async () => {
    api.draftMandate.mockRejectedValueOnce(new ApiError('server', 429))
    fireEvent.change(screen.getByLabelText(T.instructionLabel), { target: { value: 'tenggiri 50 kg' } })
    fireEvent.click(screen.getByRole('button', { name: T.draft }))
    expect(await screen.findByText(T.draftBusy)).toBeTruthy()
  })

  it('opens the mandate when a retried approval finds it already active (finding 19)', async () => {
    api.draftMandate.mockResolvedValueOnce(draft('4000000'))
    api.createMandate.mockResolvedValueOnce({ id: 'm1' })
    // The first approval went through but its reply was lost; the retry gets 409.
    api.mandateAction.mockRejectedValueOnce(new ApiError('offline', 0)).mockRejectedValueOnce(new ApiError('not_verified', 409))
    api.getMandate.mockResolvedValueOnce({ id: 'm1', status: 'active' })
    await makeDraft()
    approve()
    await screen.findByRole('alert')
    approve()
    await waitFor(() => expect(router.push).toHaveBeenCalledWith('/agent/m1'))
    expect(api.createMandate).toHaveBeenCalledTimes(1)
  })
})
