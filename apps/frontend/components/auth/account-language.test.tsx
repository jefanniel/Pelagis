// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'

const auth = vi.hoisted(() => ({ login: vi.fn(), register: vi.fn() }))
vi.mock('@/lib/api/auth', async (original) => ({ ...(await original<object>()), ...auth }))
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }) }))

import { AccountSummary } from './account-summary'
import { LoginForm } from './login-form'
import { PredictionCard } from '@/components/fish/prediction-card'
import { ApiError } from '@/lib/api/errors'

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

it('explains a wrong password in Indonesian', async () => {
  auth.login.mockRejectedValue(new ApiError('server', 401))
  render(<LoginForm />)
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'dewi' } })
  fireEvent.change(screen.getByLabelText('Kata sandi'), { target: { value: 'salah' } })
  fireEvent.click(screen.getAllByRole('button', { name: 'Masuk' }).at(-1)!)
  await waitFor(() => expect(screen.getByRole('alert').textContent).toMatch(/^Username atau kata sandi salah/))
})

it('registers with the same role values as before', async () => {
  auth.register.mockResolvedValue({ id: 'x', role: 'buyer', name: 'Sari', username: 'sari' })
  render(<LoginForm />)
  fireEvent.click(screen.getByRole('button', { name: 'Buat akun' }))
  fireEvent.change(screen.getByLabelText('Nama Anda'), { target: { value: 'Sari' } })
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'sari' } })
  fireEvent.change(screen.getByLabelText('Kata sandi'), { target: { value: 'rahasia-1' } })
  fireEvent.click(screen.getByRole('radio', { name: /Pembeli untuk usaha/ }))
  fireEvent.click(screen.getAllByRole('button', { name: 'Buat akun' }).at(-1)!)
  await waitFor(() =>
    expect(auth.register).toHaveBeenCalledWith({
      username: 'sari', password: 'rahasia-1', display_name: 'Sari', role: 'buyer',
    })
  )
})

it('keeps the operator account and identification in English', () => {
  render(<AccountSummary session={{ id: 'o', role: 'operator', name: 'Rian', username: 'rian' }} lang="en" />)
  expect(screen.getByText('Fisher / landing-site operator')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Sign out' })).toBeTruthy()
  const result = {
    prediction_id: 'p', model_version: 'v1', status: 'confident_prediction' as const, threshold: 0.8,
    verification_status: 'pending' as const, top_candidates: [],
    prediction: { species_id: 'species_tenggiri', normalized_label: 'tenggiri', confidence: 0.91 },
  }
  render(<PredictionCard result={result} onConfirm={() => {}} />)
  expect(screen.getByText('Spanish mackerel')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Confirm' })).toBeTruthy()
})
