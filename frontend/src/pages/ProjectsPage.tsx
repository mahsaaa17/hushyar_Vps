import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  FolderKanban,
  Plus,
  RefreshCw,
  AlertCircle,
  ArrowLeft,
} from 'lucide-react'
import { projectsApi } from '../api/client'
import type { Project } from '../types/project'
import ProjectCreateModal from '../components/ProjectCreateModal'

function createProjectCode(name: string) {
  const randomPart =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID().slice(0, 8)
      : Math.random().toString(36).slice(2, 10)
  const namePart = name
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 24)
  return `${namePart || 'project'}-${randomPart}`
}

export default function ProjectsPage() {
  const navigate = useNavigate()
  const [projects, setProjects] = useState<Project[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [createBusy, setCreateBusy] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const loadProjects = async () => {
    setLoading(true)
    setLoadError(null)
    try {
      setProjects(await projectsApi.list())
    } catch (error) {
      setLoadError(
        error instanceof Error ? error.message : 'پروژه‌ها بارگذاری نشدند',
      )
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadProjects()
  }, [])

  const createProject = async (name: string, description?: string) => {
    setCreateBusy(true)
    setCreateError(null)
    try {
      const created = await projectsApi.create({
        project_code: createProjectCode(name),
        name,
        description: description || null,
      })
      setProjects((current) => [created, ...current])
      setCreateOpen(false)
    } catch (error) {
      setCreateError(
        error instanceof Error ? error.message : 'پروژه ایجاد نشد',
      )
    } finally {
      setCreateBusy(false)
    }
  }

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900" dir="rtl">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-brand-700 text-white">
              <FolderKanban size={22} aria-hidden="true" />
            </span>
            <div>
              <p className="text-xs font-semibold text-brand-700">هوشیار</p>
              <p className="text-sm text-slate-500">سامانه پژوهش کیفی</p>
            </div>
          </div>
        </div>
      </header>

      <section className="mx-auto max-w-6xl px-5 py-8 sm:py-12">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-950 sm:text-3xl">
              پروژه‌های پژوهشی
            </h1>
            <p className="mt-2 text-sm text-slate-500 sm:text-base">
              پروژه مورد نظر را انتخاب کنید یا پروژه جدید ایجاد نمایید.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-brand-700 px-5 py-3 text-sm font-bold text-white shadow-sm transition hover:bg-brand-800 focus:outline-none focus:ring-4 focus:ring-brand-100"
          >
            <Plus size={18} aria-hidden="true" />
            افزودن پروژه جدید
          </button>
        </div>

        {loading ? (
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3].map((item) => (
              <div
                key={item}
                className="h-44 animate-pulse rounded-2xl border border-slate-200 bg-white"
              />
            ))}
          </div>
        ) : loadError ? (
          <div className="mt-8 rounded-2xl border border-red-200 bg-red-50 p-5 text-right">
            <div className="flex items-start gap-3">
              <AlertCircle
                className="mt-0.5 shrink-0 text-red-600"
                size={20}
                aria-hidden="true"
              />
              <div>
                <h2 className="font-bold text-red-800">بارگذاری پروژه‌ها ممکن نیست</h2>
                <p className="mt-1 text-sm text-red-700">{loadError}</p>
                <button
                  type="button"
                  onClick={() => void loadProjects()}
                  className="mt-4 inline-flex items-center gap-2 rounded-lg border border-red-300 bg-white px-3 py-2 text-sm font-semibold text-red-700"
                >
                  <RefreshCw size={16} />
                  تلاش دوباره
                </button>
              </div>
            </div>
          </div>
        ) : projects.length === 0 ? (
          <div className="mt-8 rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
            <FolderKanban
              className="mx-auto text-slate-400"
              size={36}
              aria-hidden="true"
            />
            <h2 className="mt-4 font-bold text-slate-800">هنوز پروژه‌ای ندارد</h2>
            <p className="mt-2 text-sm text-slate-500">
              برای شروع، یک پروژه پژوهشی جدید ایجاد کنید.
            </p>
          </div>
        ) : (
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {projects.map((project) => (
              <button
                type="button"
                key={project.id}
                onClick={() => navigate(`/projects/${project.id}`)}
                className="group min-h-44 rounded-2xl border border-slate-200 bg-white p-5 text-right shadow-sm transition hover:-translate-y-0.5 hover:border-brand-200 hover:shadow-md"
              >
                <div className="flex items-start justify-between gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-700">
                    <FolderKanban size={20} aria-hidden="true" />
                  </span>
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-600">
                    {project.status === 'active' ? 'فعال' : 'بایگانی'}
                  </span>
                </div>
                <h2 className="mt-5 line-clamp-2 text-base font-bold leading-7 text-slate-900">
                  {project.name}
                </h2>
                {project.description ? (
                  <p className="mt-2 line-clamp-2 text-sm leading-6 text-slate-500">
                    {project.description}
                  </p>
                ) : (
                  <p className="mt-2 text-sm text-slate-400">بدون توضیح</p>
                )}
                <span className="mt-5 flex items-center gap-1 text-sm font-semibold text-brand-700">
                  ورود به پروژه
                  <ArrowLeft
                    size={16}
                    className="transition group-hover:-translate-x-1"
                    aria-hidden="true"
                  />
                </span>
              </button>
            ))}
          </div>
        )}
      </section>

      <ProjectCreateModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreate={createProject}
        busy={createBusy}
        error={createError}
      />
    </main>
  )
}
