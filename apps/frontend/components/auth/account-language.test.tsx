// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const auth = vi.hoisted(() => ({ login: vi.fn(), register: vi.fn() }))
vi.mock('@/lib/api/auth', async (original) => ({ ...(await original<object>()), ...auth }))
const agent = vi.hoisted(() => ({ getAgentSettings: vi.fn() }))
vi.mock('@/lib/api/agent', async (original) => ({ ...(await original<object>()), ...agent }))
vi.mock('next/navigation', () => ({ useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }) }))

import { AccountSummary } from './account-summary'
import { LoginForm } from './login-form'
import { PredictionCard } from '@/components/fish/prediction-card'
import { ApiError } from '@/lib/api/errors'

const RESET_NOTICE = 'Data demo dikembalikan ke awal setiap hari pukul 03.00 WIB.'

beforeEach(() => {
  agent.getAgentSettings.mockResolvedValue({ demo_mode: false, demo_reset: true, push_public_key: null })
})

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

it('says next to the demo accounts and on the sign-up form that the data resets daily', async () => {
  render(<LoginForm />)
  expect(screen.queryByText(RESET_NOTICE)).toBeNull()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Pakai akun demo' }))
  expect(await screen.findByText(RESET_NOTICE)).toBeTruthy()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Pakai akun demo' }))
  fireEvent.click(screen.getByRole('button', { name: 'Buat akun' }))
  expect(screen.getByText(RESET_NOTICE)).toBeTruthy()
})

it('does not claim a daily reset where there is none', async () => {
  agent.getAgentSettings.mockResolvedValue({ demo_mode: false, demo_reset: false, push_public_key: null })
  render(<LoginForm />)
  fireEvent.click(screen.getByRole('button', { name: 'Buat akun' }))
  await waitFor(() => expect(agent.getAgentSettings).toHaveBeenCalled())
  expect(screen.queryByText(RESET_NOTICE)).toBeNull()
})

it('shows the operator account and identification in Indonesian', () => {
  render(<AccountSummary session={{ id: 'o', role: 'operator', name: 'Rian', username: 'rian' }} lang="id" />)
  expect(screen.getByText('Petugas pelelangan')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Keluar' })).toBeTruthy()
  const result = {
    prediction_id: 'p', model_version: 'v1', status: 'confident_prediction' as const, threshold: 0.8,
    verification_status: 'pending' as const, top_candidates: [],
    prediction: { species_id: 'species_tenggiri', normalized_label: 'tenggiri', confidence: 0.91 },
  }
  render(<PredictionCard result={result} onConfirm={() => {}} lang="id" />)
  expect(screen.getByText('Tenggiri')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Pastikan jenis ikan' })).toBeTruthy()
})
