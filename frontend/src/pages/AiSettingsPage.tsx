import { useEffect, useState, type FormEvent } from 'react'
import {
  CheckCircle2,
  CircleAlert,
  LoaderCircle,
  Save,
  Trash2,
} from 'lucide-react'
import AppHeader from '../components/AppHeader'
import { aiSettingsApi } from '../api/client'

const defaultModels: Record<string, string> = {
  groq: 'openai/gpt-oss-120b',
  openai: 'gpt-4.1-mini',
}

type ConnectionState = 'untested' | 'success' | 'error'

export default function AiSettingsPage() {
  const [provider, setProvider] = useState('groq')
  const [model, setModel] = useState(defaultModels.groq)
  const [apiKey, setApiKey] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [hasApiKey, setHasApiKey] = useState(false)
  const [connectionState, setConnectionState] =
    useState<ConnectionState>('untested')

  useEffect(() => {
    let active = true
    aiSettingsApi
      .get()
      .then((settings) => {
        if (!active) return
        if (settings.provider && defaultModels[settings.provider]) {
          setProvider(settings.provider)
        }
        if (settings.model) setModel(settings.model)
        setHasApiKey(settings.has_api_key)
      })
      .catch((loadError) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'بارگذاری تنظیمات ممکن نبود',
          )
        }
      })
      .finally(() => active && setLoading(false))
    return () => {
      active = false
    }
  }, [])

  const save = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    setError(null)
    setMessage(null)
    try {
      await aiSettingsApi.save({
        provider,
        model: model.trim(),
        api_key: apiKey.trim() || undefined,
      })
      setApiKey('')
      setHasApiKey(true)
      setConnectionState('untested')
      setMessage('تنظیمات رمزگذاری و در سطح کل سامانه ذخیره شد.')
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : 'ذخیره تنظیمات ممکن نبود',
      )
    } finally {
      setSaving(false)
    }
  }

  const testConnection = async () => {
    setTesting(true)
    setError(null)
    setMessage(null)
    try {
      await aiSettingsApi.test({
        provider,
        model: model.trim(),
        api_key: apiKey.trim() || undefined,
      })
      setConnectionState('success')
      setMessage(`اتصال واقعی به ${provider === 'groq' ? 'Groq' : 'OpenAI'} با موفقیت برقرار شد.`)
    } catch (testError) {
      setConnectionState('error')
      setError(
        testError instanceof Error
          ? testError.message
          : 'آزمون اتصال ناموفق بود',
      )
    } finally {
      setTesting(false)
    }
  }

  const removeSettings = async () => {
    if (!window.confirm('کلید API و تنظیمات فعلی هوش مصنوعی حذف شود؟')) return
    setRemoving(true)
    setError(null)
    setMessage(null)
    try {
      await aiSettingsApi.remove()
      setProvider('groq')
      setModel(defaultModels.groq)
      setApiKey('')
      setHasApiKey(false)
      setConnectionState('untested')
      setMessage('کلید API و تنظیمات ذخیره‌شده حذف شد.')
    } catch (removeError) {
      setError(
        removeError instanceof Error
          ? removeError.message
          : 'حذف تنظیمات ممکن نبود',
      )
    } finally {
      setRemoving(false)
    }
  }

  const busy = saving || testing || removing

  return (
    <main className="min-h-screen bg-slate-50" dir="rtl">
      <AppHeader />
      <div className="mx-auto max-w-3xl px-5 py-8">
        <h1 className="text-2xl font-bold text-slate-950">
          تنظیمات هوش مصنوعی
        </h1>
        <p className="mt-2 text-sm leading-7 text-slate-500">
          تنظیمات در سطح کل سامانه ذخیره می‌شوند و همه پروژه‌ها از ارائه‌دهنده فعال استفاده می‌کنند.
        </p>

        {loading ? (
          <div role="status" className="mt-6 flex items-center gap-2 text-slate-500">
            <LoaderCircle size={18} className="animate-spin" />
            در حال بارگذاری تنظیمات…
          </div>
        ) : (
          <form
            onSubmit={save}
            className="mt-6 rounded-2xl border border-slate-200 bg-white p-5 sm:p-6"
          >
            {error ? (
              <p role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </p>
            ) : null}
            {message ? (
              <p role="status" className="mb-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
                <CheckCircle2 size={16} />
                {message}
              </p>
            ) : null}

            <div
              role="status"
              className={`mb-5 flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${
                connectionState === 'success'
                  ? 'bg-emerald-50 text-emerald-700'
                  : connectionState === 'error'
                    ? 'bg-red-50 text-red-700'
                    : 'bg-slate-50 text-slate-600'
              }`}
            >
              {connectionState === 'success' ? (
                <CheckCircle2 size={17} />
              ) : connectionState === 'error' ? (
                <CircleAlert size={17} />
              ) : (
                <CircleAlert size={17} />
              )}
              {connectionState === 'success'
                ? 'اتصال با موفقیت آزموده شد.'
                : connectionState === 'error'
                  ? 'آخرین آزمون اتصال ناموفق بود.'
                  : hasApiKey
                    ? 'کلید ذخیره شده است؛ اتصال هنوز آزموده نشده.'
                    : 'کلید API هنوز تنظیم نشده است.'}
            </div>

            <label className="block">
              <span className="mb-2 block text-sm font-semibold text-slate-700">
                ارائه‌دهنده
              </span>
              <select
                value={provider}
                onChange={(event) => {
                  const nextProvider = event.target.value
                  setProvider(nextProvider)
                  setModel(defaultModels[nextProvider])
                  setConnectionState('untested')
                  setMessage(null)
                  setError(null)
                }}
                disabled={busy}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-3 text-sm"
              >
                <option value="groq">Groq</option>
                <option value="openai">OpenAI</option>
              </select>
            </label>

            <label className="mt-4 block">
              <span className="mb-2 block text-sm font-semibold text-slate-700">
                مدل
              </span>
              <input
                list="provider-model-options"
                value={model}
                onChange={(event) => {
                  setModel(event.target.value)
                  setConnectionState('untested')
                }}
                required
                disabled={busy}
                className="w-full rounded-xl border border-slate-300 px-3 py-3 text-sm"
                placeholder="شناسه مدل ارائه‌دهنده"
                dir="ltr"
              />
              <datalist id="provider-model-options">
                {provider === 'groq' ? (
                  <>
                    <option value="openai/gpt-oss-120b" />
                    <option value="llama-3.3-70b-versatile" />
                  </>
                ) : (
                  <>
                    <option value="gpt-4.1-mini" />
                    <option value="gpt-4.1" />
                  </>
                )}
              </datalist>
              <span className="mt-1 block text-xs text-slate-500">
                شناسه مدل را می‌توانید دستی وارد کنید؛ در دسترس بودن آن به حساب ارائه‌دهنده بستگی دارد.
              </span>
            </label>

            <label className="mt-4 block">
              <span className="mb-2 block text-sm font-semibold text-slate-700">
                کلید API
              </span>
              <input
                type="password"
                value={apiKey}
                onChange={(event) => {
                  setApiKey(event.target.value)
                  setConnectionState('untested')
                }}
                disabled={busy}
                className="w-full rounded-xl border border-slate-300 px-3 py-3 text-sm"
                placeholder={
                  hasApiKey
                    ? 'کلید ذخیره‌شده نمایش داده نمی‌شود؛ برای جایگزینی وارد کنید'
                    : 'کلید API را وارد کنید'
                }
                autoComplete="new-password"
                dir="ltr"
              />
              <span className="mt-1 block text-xs text-slate-500">
                کلید فقط به backend فرستاده و با کلید رمزنگاری محیط سرور ذخیره می‌شود.
              </span>
            </label>

            <div className="mt-6 flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={busy || !model.trim() || (!hasApiKey && !apiKey.trim())}
                className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
              >
                {saving ? (
                  <LoaderCircle size={17} className="animate-spin" />
                ) : (
                  <Save size={17} />
                )}
                {saving ? 'در حال ذخیره…' : 'ذخیره تنظیمات'}
              </button>
              <button
                type="button"
                onClick={() => void testConnection()}
                disabled={busy || !model.trim() || (!hasApiKey && !apiKey.trim())}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-300 px-4 py-2.5 text-sm font-bold text-slate-700 disabled:opacity-50"
              >
                {testing ? (
                  <LoaderCircle size={17} className="animate-spin" />
                ) : (
                  <CheckCircle2 size={17} />
                )}
                {testing ? 'در حال آزمون…' : 'آزمون اتصال واقعی'}
              </button>
              {hasApiKey ? (
                <button
                  type="button"
                  onClick={() => void removeSettings()}
                  disabled={busy}
                  className="inline-flex items-center gap-2 rounded-xl border border-red-200 px-4 py-2.5 text-sm font-bold text-red-700 disabled:opacity-50"
                >
                  {removing ? (
                    <LoaderCircle size={17} className="animate-spin" />
                  ) : (
                    <Trash2 size={17} />
                  )}
                  حذف کلید و تنظیمات
                </button>
              ) : null}
            </div>
          </form>
        )}
      </div>
    </main>
  )
}
