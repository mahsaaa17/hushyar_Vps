import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ChevronLeft,
  ChevronDown,
  FileText,
  Layers3,
  RefreshCw,
  UploadCloud,
} from 'lucide-react'
import AppHeader from '../components/AppHeader'
import {
  interviewsApi,
  projectsApi,
  stage1Api,
  stagesApi,
} from '../api/client'
import type {
  Interview,
  InterviewAnalysisInput,
  Project,
  StageVersion,
} from '../types/project'

const stages = [
  {
    number: 1,
    title: 'بازبینی مفاهیم و کدهای اولیه',
    description: 'مرور مفاهیم اولیه استخراج‌شده و شواهد مرتبط',
  },
  {
    number: 2,
    title: 'کدگذاری محوری و مدل پارادایمی',
    description: 'بررسی روابط محوری و ساختار پارادایم پژوهش',
  },
  {
    number: 3,
    title: 'مخازن پارادایمی',
    description: 'دسته‌بندی مفاهیم در پنج مخزن پارادایمی',
  },
  {
    number: 4,
    title: 'توسعه مقوله‌ها و زیرمقوله‌ها',
    description: 'توسعه مقوله‌ها، ویژگی‌ها، ابعاد و زیرمقوله‌ها',
  },
  {
    number: 5,
    title: 'یکپارچه‌سازی نظری و مدل نهایی',
    description: 'اتصال مقوله‌ها و ساخت مدل نظری نهایی',
  },
] as const

export default function ProjectWorkspacePage() {
  const { projectId } = useParams()
  const [project, setProject] = useState<Project | null>(null)
  const [interviews, setInterviews] = useState<Interview[]>([])
  const [versions, setVersions] = useState<Record<number, StageVersion[]>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [interviewsExpanded, setInterviewsExpanded] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [selectedInterviewId, setSelectedInterviewId] = useState<string | null>(null)
  const [interviewDetail, setInterviewDetail] =
    useState<InterviewAnalysisInput | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)
  const detailRequestId = useRef(0)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const loadWorkspace = async () => {
    if (!projectId) return
    setLoading(true)
    setError(null)
    try {
      const [projectResult, interviewResult] = await Promise.all([
        projectsApi.get(projectId),
        interviewsApi.list(projectId),
      ])
      setProject(projectResult)
      setInterviews(interviewResult)

      const versionEntries = await Promise.all(
        stages.map(async (stage) => [
          stage.number,
          await stagesApi.versions(projectId, stage.number),
        ] as const),
      )
      setVersions(Object.fromEntries(versionEntries))
    } catch (loadError) {
      setError(
        loadError instanceof Error
          ? loadError.message
          : 'اطلاعات پروژه بارگذاری نشد',
      )
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadWorkspace()
  }, [projectId])

  useEffect(
    () => () => {
      detailRequestId.current += 1
    },
    [projectId],
  )

  const loadInterviewDetail = async (interviewId: string) => {
    if (!projectId) return
    detailRequestId.current += 1
    const requestId = detailRequestId.current
    setSelectedInterviewId(interviewId)
    setInterviewDetail(null)
    setDetailError(null)
    setDetailLoading(true)
    try {
      const result = await stage1Api.analysisInput(projectId, interviewId)
      if (requestId === detailRequestId.current) setInterviewDetail(result)
    } catch (loadError) {
      if (requestId === detailRequestId.current) {
        setDetailError(
          loadError instanceof Error
            ? loadError.message
            : 'اطلاعات مصاحبه بارگذاری نشد',
        )
      }
    } finally {
      if (requestId === detailRequestId.current) setDetailLoading(false)
    }
  }

  const closeInterviewDetail = () => {
    detailRequestId.current += 1
    setSelectedInterviewId(null)
    setInterviewDetail(null)
    setDetailError(null)
    setDetailLoading(false)
  }

  const uploadInterview = async (file: File) => {
    if (!projectId) return
    setUploading(true)
    setUploadError(null)
    try {
      await interviewsApi.upload(projectId, file)
      setInterviews(await interviewsApi.list(projectId))
      setInterviewsExpanded(true)
      closeInterviewDetail()
    } catch (uploadFailure) {
      setUploadError(
        uploadFailure instanceof Error
          ? uploadFailure.message
          : 'بارگذاری مصاحبه انجام نشد',
      )
    } finally {
      setUploading(false)
    }
  }

  const stageStatus = (stageNumber: number) => {
    const stageVersions = versions[stageNumber] || []
    if (stageVersions.some((version) => version.status === 'approved')) {
      return 'تایید شده'
    }
    if (stageVersions.some((version) => version.status === 'under_review')) {
      return 'در حال بررسی'
    }
    if (stageVersions.length > 0) {
      return 'آماده بررسی'
    }
    return 'آماده بررسی'
  }

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900" dir="rtl">
      <AppHeader />
      <div className="mx-auto max-w-7xl px-5 py-6 sm:py-8">
        <nav
          className="flex items-center gap-2 text-sm text-slate-500"
          aria-label="breadcrumb"
        >
          <Link to="/projects" className="hover:text-brand-700">
            پروژه‌های پژوهشی
          </Link>
          <ChevronLeft size={15} aria-hidden="true" />
          <span className="truncate font-semibold text-slate-700">
            {project?.name || 'فضای پروژه'}
          </span>
        </nav>

        {loading ? (
          <div className="mt-8 space-y-4">
            {[1, 2, 3].map((item) => (
              <div
                key={item}
                className="h-28 animate-pulse rounded-2xl border border-slate-200 bg-white"
              />
            ))}
          </div>
        ) : error ? (
          <div className="mt-8 rounded-2xl border border-red-200 bg-red-50 p-5">
            <div className="flex items-start gap-3">
              <AlertCircle className="mt-0.5 text-red-600" size={20} />
              <div>
                <h1 className="font-bold text-red-800">اطلاعات پروژه بارگذاری نشد</h1>
                <p className="mt-1 text-sm text-red-700">{error}</p>
                <button
                  type="button"
                  onClick={() => void loadWorkspace()}
                  className="mt-4 inline-flex items-center gap-2 rounded-lg border border-red-300 bg-white px-3 py-2 text-sm font-semibold text-red-700"
                >
                  <RefreshCw size={16} />
                  تلاش دوباره
                </button>
              </div>
            </div>
          </div>
        ) : (
          <>
            <section className="mt-6">
              <p className="text-sm font-semibold text-brand-700">فضای پروژه</p>
              <h1 className="mt-1 text-2xl font-bold leading-9 text-slate-950 sm:text-3xl">
                {project?.name}
              </h1>
              {project?.description ? (
                <p className="mt-2 max-w-3xl text-sm leading-7 text-slate-600">
                  {project.description}
                </p>
              ) : null}
            </section>

            <section className="mt-8 rounded-2xl border border-slate-200 bg-white">
              <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
                <button
                  type="button"
                  aria-expanded={interviewsExpanded}
                  aria-controls="project-interviews-list"
                  onClick={() => setInterviewsExpanded((expanded) => !expanded)}
                  className="flex min-w-0 items-center gap-3 text-right"
                >
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-50 text-sky-700">
                    <FileText size={18} aria-hidden="true" />
                  </span>
                  <span className="min-w-0">
                    <span className="flex items-center gap-2 font-bold text-slate-900">
                      مصاحبه‌ها
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-600">
                        {interviews.length}
                      </span>
                    </span>
                    <span className="mt-0.5 block text-xs text-slate-500">
                      مصاحبه‌های وارد‌شده برای این پروژه
                    </span>
                  </span>
                  <ChevronDown
                    size={18}
                    aria-hidden="true"
                    className={`shrink-0 text-slate-500 transition-transform ${
                      interviewsExpanded ? 'rotate-180' : ''
                    }`}
                  />
                </button>
                <div className="shrink-0">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    className="hidden"
                    aria-label="انتخاب فایل مصاحبه"
                    onChange={(event) => {
                      const file = event.currentTarget.files?.[0]
                      event.currentTarget.value = ''
                      if (file) void uploadInterview(file)
                    }}
                  />
                  <button
                    type="button"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                    aria-label={
                      uploading ? 'در حال بارگذاری مصاحبه' : 'افزودن مصاحبه جدید'
                    }
                    className="inline-flex items-center gap-2 rounded-xl border border-brand-200 bg-brand-50 px-3 py-2 text-sm font-semibold text-brand-700 disabled:cursor-wait disabled:opacity-60"
                  >
                    {uploading ? (
                      <RefreshCw size={16} className="animate-spin" aria-hidden="true" />
                    ) : (
                      <UploadCloud size={16} aria-hidden="true" />
                    )}
                    <span className="hidden sm:inline">
                      {uploading ? 'در حال بارگذاری' : 'افزودن مصاحبه جدید'}
                    </span>
                  </button>
                </div>
              </div>

              {uploadError ? (
                <div role="alert" className="mx-5 mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
                  {uploadError}
                </div>
              ) : null}

              {interviewsExpanded ? (
                <div id="project-interviews-list">
                  {selectedInterviewId ? (
                    <div className="p-5">
                      <button
                        type="button"
                        onClick={closeInterviewDetail}
                        className="mb-5 inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <ChevronLeft size={16} aria-hidden="true" />
                        بازگشت به فهرست مصاحبه‌ها
                      </button>

                      {detailLoading ? (
                        <p role="status" className="py-8 text-center text-sm text-slate-500">
                          در حال بارگذاری محتوای مصاحبه…
                        </p>
                      ) : detailError ? (
                        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                          <p>{detailError}</p>
                          <button
                            type="button"
                            onClick={() => void loadInterviewDetail(selectedInterviewId)}
                            className="mt-3 inline-flex items-center gap-2 font-semibold"
                          >
                            <RefreshCw size={15} aria-hidden="true" />
                            تلاش دوباره
                          </button>
                        </div>
                      ) : interviewDetail ? (
                        <div>
                          <h3 className="text-lg font-bold text-slate-900">
                            {interviewDetail.interview.title || interviewDetail.interview.interview_code}
                          </h3>
                          <dl className="mt-3 grid gap-2 text-sm text-slate-600 sm:grid-cols-3">
                            <div>
                              <dt className="font-semibold text-slate-700">کد مصاحبه</dt>
                              <dd>{interviewDetail.interview.interview_code}</dd>
                            </div>
                            <div>
                              <dt className="font-semibold text-slate-700">تاریخ ثبت</dt>
                              <dd>{new Date(interviewDetail.interview.created_at).toLocaleDateString('fa-IR')}</dd>
                            </div>
                            <div>
                              <dt className="font-semibold text-slate-700">تعداد متن‌های منبع</dt>
                              <dd>{interviewDetail.summary.passages_count}</dd>
                            </div>
                          </dl>
                          {typeof interviewDetail.interview.metadata?.filename === 'string' ? (
                            <p className="mt-2 text-xs text-slate-500">
                              فایل: {interviewDetail.interview.metadata.filename}
                            </p>
                          ) : null}
                          <h4 className="mt-6 border-b border-slate-100 pb-2 font-bold text-slate-800">
                            جدول اصلی مصاحبه
                          </h4>
                          {interviewDetail.table_rows?.length ? (
                            <div className="mt-3 max-h-[70vh] overflow-auto rounded-xl border border-slate-200">
                              <table
                                className="w-full min-w-[760px] table-fixed border-collapse text-right"
                                dir="rtl"
                              >
                                <thead className="sticky top-0 z-10 bg-slate-100">
                                  <tr>
                                    <th scope="col" className="w-[36%] border-b border-l border-slate-200 px-4 py-3 text-sm font-bold text-slate-800">
                                      متن مصاحبه
                                    </th>
                                    <th scope="col" className="w-[40%] border-b border-l border-slate-200 px-4 py-3 text-sm font-bold text-slate-800">
                                      مفاهیم معنادار
                                    </th>
                                    <th scope="col" className="w-[24%] border-b border-slate-200 px-4 py-3 text-sm font-bold text-slate-800">
                                      کد
                                    </th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {interviewDetail.table_rows.map((row) => (
                                    <tr key={row.word_row} className="align-top">
                                      <td className="border-b border-l border-slate-200 px-4 py-3 text-sm leading-7 whitespace-pre-wrap text-slate-800">
                                        {row.interview_text || ''}
                                      </td>
                                      <td className="border-b border-l border-slate-200 px-4 py-3 text-sm leading-7 whitespace-pre-wrap text-slate-800">
                                        {row.concept_text || ''}
                                      </td>
                                      <td className="border-b border-slate-200 px-4 py-3 text-sm leading-7 text-slate-800">
                                        {row.codes.join('\n')}
                                      </td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          ) : interviewDetail.passages.length ? (
                            <div className="mt-3 rounded-xl border border-slate-200 overflow-auto">
                              <table className="w-full min-w-[760px] table-fixed border-collapse text-right" dir="rtl">
                                <thead className="bg-slate-100">
                                  <tr>
                                    <th scope="col" className="w-[36%] border-b border-l border-slate-200 px-4 py-3 text-sm font-bold">متن مصاحبه</th>
                                    <th scope="col" className="w-[40%] border-b border-l border-slate-200 px-4 py-3 text-sm font-bold">مفاهیم معنادار</th>
                                    <th scope="col" className="w-[24%] border-b border-slate-200 px-4 py-3 text-sm font-bold">کد</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {interviewDetail.passages.map((passage) => (
                                    <tr key={passage.id} className="align-top">
                                      <td className="border-b border-l border-slate-200 px-4 py-3 text-sm leading-7 whitespace-pre-wrap">{passage.passage_text}</td>
                                      <td className="border-b border-l border-slate-200 px-4 py-3 text-sm leading-7">—</td>
                                      <td className="border-b border-slate-200 px-4 py-3 text-sm leading-7">—</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          ) : (
                            <p className="py-6 text-sm text-slate-500">
                              برای این مصاحبه متن منبعی ثبت نشده است.
                            </p>
                          )}
                        </div>
                      ) : null}
                    </div>
                  ) : interviews.length === 0 ? (
                    <div className="px-5 py-10 text-center">
                      <p className="font-semibold text-slate-700">مصاحبه‌ای ثبت نشده است</p>
                      <p className="mt-2 text-sm text-slate-500">
                        فایل DOCX ساختاریافته پروژه را برای افزودن مصاحبه انتخاب کنید.
                      </p>
                    </div>
                  ) : (
                    <div className="divide-y divide-slate-100">
                      {interviews.map((interview) => (
                        <div
                          key={interview.id}
                          className="flex items-center justify-between gap-4 px-5 py-4"
                        >
                          <div>
                            <p className="font-semibold text-slate-800">
                              {interview.title || interview.interview_code}
                            </p>
                            <p className="mt-1 text-xs text-slate-500">
                              کد مصاحبه: {interview.interview_code}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => void loadInterviewDetail(interview.id)}
                            className="rounded-lg px-3 py-2 text-sm font-semibold text-brand-700 hover:bg-brand-50"
                          >
                            نمایش
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : null}
            </section>

            <section className="mt-8">
              <div className="mb-4 flex items-center gap-3">
                <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-violet-50 text-violet-700">
                  <Layers3 size={18} aria-hidden="true" />
                </span>
                <div>
                  <h2 className="font-bold text-slate-900">مراحل پژوهش</h2>
                  <p className="mt-0.5 text-xs text-slate-500">
                    مراحل تحلیل پروژه
                  </p>
                </div>
              </div>

              <div className="grid gap-3">
                {stages.map((stage) => (
                  <Link
                    key={stage.number}
                    to={`/projects/${projectId}/stages/${stage.number}`}
                    className="group flex items-center gap-4 rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-brand-200 hover:shadow-sm sm:p-5"
                  >
                    <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-brand-700 text-lg font-black text-white">
                      {String(stage.number).padStart(2, '0')}
                    </span>
                    <div className="min-w-0 flex-1">
                      <h3 className="text-base font-bold text-slate-900">
                        {stage.title}
                      </h3>
                      <p className="mt-1 text-sm leading-6 text-slate-500">
                        {stage.description}
                      </p>
                    </div>
                    <div className="hidden text-left sm:block">
                      <span className="block rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-600">
                        {stageStatus(stage.number)}
                      </span>
                      <span className="mt-2 flex items-center gap-1 text-sm font-semibold text-brand-700">
                        ورود
                        <ChevronLeft
                          size={16}
                          className="transition group-hover:-translate-x-1"
                        />
                      </span>
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          </>
        )}
      </div>
    </main>
  )
}
