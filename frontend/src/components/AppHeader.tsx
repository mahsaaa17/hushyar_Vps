import { ArrowRight, Bot, FolderKanban } from 'lucide-react'
import { Link } from 'react-router-dom'

type Props = {
  showBackToProjects?: boolean
  backLabel?: string
}

export default function AppHeader({
  showBackToProjects = true,
  backLabel = 'پروژه‌های پژوهشی',
}: Props) {
  return (
    <header className="border-b border-slate-200 bg-white" dir="rtl">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-5 py-4">
        <div className="flex items-center gap-3">
          <Link
            to="/projects"
            className="flex items-center gap-3"
            aria-label="بازگشت به پروژه‌های پژوهشی"
          >
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-700 text-white">
              <FolderKanban size={20} aria-hidden="true" />
            </span>
            <span>
              <span className="block text-xs font-bold text-brand-700">هوشیار</span>
              <span className="block text-sm text-slate-500">سامانه پژوهش کیفی</span>
            </span>
          </Link>
        </div>
        <div className="flex items-center gap-2">
          {showBackToProjects ? (
            <Link
              to="/projects"
              className="hidden items-center gap-2 rounded-lg px-3 py-2 text-sm font-semibold text-slate-600 hover:bg-slate-100 sm:flex"
            >
              <ArrowRight size={16} aria-hidden="true" />
              {backLabel}
            </Link>
          ) : null}
          <Link
            to="/settings/ai"
            className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Bot size={17} aria-hidden="true" />
            <span className="hidden sm:inline">تنظیمات هوش مصنوعی</span>
          </Link>
        </div>
      </div>
    </header>
  )
}
