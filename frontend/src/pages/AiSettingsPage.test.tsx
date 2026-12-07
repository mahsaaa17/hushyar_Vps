import { MemoryRouter } from 'react-router-dom'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AiSettingsPage from './AiSettingsPage'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderSettings(settings: {
  configured: boolean
  provider: string | null
  model: string | null
  has_api_key: boolean
} = {
  configured: false,
  provider: null,
  model: null,
  has_api_key: false,
}) {
  vi.mocked(fetch).mockResolvedValueOnce(jsonResponse(settings))
  return render(
    <MemoryRouter>
      <AiSettingsPage />
    </MemoryRouter>,
  )
}

describe('AiSettingsPage', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('loads global settings without exposing a saved API key', async () => {
    renderSettings({
      configured: true,
      provider: 'groq',
      model: 'openai/gpt-oss-120b',
      has_api_key: true,
    })

    expect(await screen.findByDisplayValue('openai/gpt-oss-120b')).toBeInTheDocument()
    expect(screen.getByText(/کلید ذخیره شده است/)).toBeInTheDocument()
    expect(
      screen.getByPlaceholderText(/کلید ذخیره‌شده نمایش داده نمی‌شود/),
    ).toHaveValue('')
    expect(screen.getByLabelText('ارائه‌دهنده')).toHaveValue('groq')
  })

  it('saves the selected provider and key, then clears the key input', async () => {
    const user = userEvent.setup()
    renderSettings()
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({
      saved: true,
      provider: 'openai',
      model: 'gpt-4.1-mini',
      has_api_key: true,
    }))

    await user.selectOptions(await screen.findByLabelText('ارائه‌دهنده'), 'openai')
    await user.clear(screen.getByPlaceholderText('شناسه مدل ارائه‌دهنده'))
    await user.type(screen.getByPlaceholderText('شناسه مدل ارائه‌دهنده'), 'gpt-4.1-mini')
    const secret = 'sk-test-never-render'
    await user.type(screen.getByPlaceholderText('کلید API را وارد کنید'), secret)
    await user.click(screen.getByRole('button', { name: 'ذخیره تنظیمات' }))

    expect(await screen.findByText(/تنظیمات رمزگذاری/)).toBeInTheDocument()
    expect(
      screen.getByPlaceholderText(/کلید ذخیره‌شده نمایش داده نمی‌شود/),
    ).toHaveValue('')
    expect(document.body).not.toHaveTextContent(secret)
    const saveCall = vi.mocked(fetch).mock.calls.find(
      ([url, options]) => url === '/api/settings/ai' && options?.method === 'PUT',
    )
    expect(saveCall).toBeDefined()
    expect(JSON.parse(String(saveCall?.[1]?.body))).toEqual({
      provider: 'openai',
      model: 'gpt-4.1-mini',
      api_key: secret,
    })
  })

  it('tests the selected provider using the actual connection endpoint', async () => {
    const user = userEvent.setup()
    renderSettings()
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({
      success: true,
      provider: 'groq',
      model: 'openai/gpt-oss-120b',
    }))

    await screen.findByLabelText('ارائه‌دهنده')
    await user.type(screen.getByPlaceholderText('کلید API را وارد کنید'), 'gsk-test')
    await user.click(screen.getByRole('button', { name: 'آزمون اتصال واقعی' }))

    expect(await screen.findByText(/اتصال واقعی به Groq با موفقیت برقرار شد/)).toBeInTheDocument()
    expect(screen.getByPlaceholderText('کلید API را وارد کنید')).toHaveValue('gsk-test')
    const testCall = vi.mocked(fetch).mock.calls.find(
      ([url, options]) => url === '/api/settings/ai/test' && options?.method === 'POST',
    )
    expect(testCall).toBeDefined()
    expect(JSON.parse(String(testCall?.[1]?.body))).toMatchObject({
      provider: 'groq',
      model: 'openai/gpt-oss-120b',
      api_key: 'gsk-test',
    })
  })

  it('shows provider errors in Persian', async () => {
    const user = userEvent.setup()
    renderSettings()
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({
      detail: 'سهمیه یا اعتبار حساب ارائه‌دهنده کافی نیست.',
    }, 502))
    await screen.findByLabelText('ارائه‌دهنده')
    await user.type(screen.getByPlaceholderText('کلید API را وارد کنید'), 'bad-key')
    await user.click(screen.getByRole('button', { name: 'آزمون اتصال واقعی' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'سهمیه یا اعتبار حساب ارائه‌دهنده کافی نیست.',
    )
  })

  it('removes the saved global key and configuration', async () => {
    const user = userEvent.setup()
    vi.stubGlobal('confirm', vi.fn(() => true))
    renderSettings({
      configured: true,
      provider: 'openai',
      model: 'gpt-4.1-mini',
      has_api_key: true,
    })
    vi.mocked(fetch).mockResolvedValueOnce(jsonResponse({
      deleted: true,
      configured: false,
      has_api_key: false,
    }))
    await user.click(await screen.findByRole('button', { name: 'حذف کلید و تنظیمات' }))
    expect(await screen.findByText(/کلید API و تنظیمات ذخیره‌شده حذف شد/)).toBeInTheDocument()
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith(
        '/api/settings/ai',
        expect.objectContaining({ method: 'DELETE' }),
      )
    })
    expect(screen.queryByRole('button', { name: 'حذف کلید و تنظیمات' })).not.toBeInTheDocument()
  })
})
