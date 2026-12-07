import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import {
  CheckCircle2,
  LoaderCircle,
  Play,
  Square,
  Pause,
} from 'lucide-react'
import AppHeader from '../components/AppHeader'
import {
  aiSettingsApi,
  interviewsApi,
  jobsApi,
  stage1Api,
  stage2Api,
  stage3Api,
  stage4Api,
  stage5Api,
  stagesApi,
} from '../api/client'
import type {
  AxialProposal,
  CategoryDevelopmentItem,
  ConceptReview,
  Interview,
  MergeProposal,
  ParadigmRepositoryItem,
  StageVersion,
  TheoreticalModel,
} from '../types/project'

const STAGE_TITLES: Record<number, string> = {
  1: 'بازبینی مفاهیم و کدهای اولیه',
  2: 'کدگذاری محوری و مدل پارادایمی',
  3: 'مخازن پارادایمی',
  4: 'توسعه مقوله‌ها و زیرمقوله‌ها',
  5: 'یکپارچه‌سازی نظری و مدل نهایی',
}

type StageContentProps = {
  stage: number
  reviews: ConceptReview[]
  axial: AxialProposal | null
  repositories: Record<string, ParadigmRepositoryItem[]>
  categories: CategoryDevelopmentItem[]
  merges: MergeProposal[]
  models: TheoreticalModel[]
  selectedVersionId: string
  decideReview: (
    reviewId: string,
    decision: string,
    approvedText?: string,
  ) => Promise<void>
  approveVersion: () => Promise<void>
}

function StageContent({
  stage,
  reviews,
  axial,
  repositories,
  categories,
  merges,
  models,
  selectedVersionId,
  decideReview,
  approveVersion,
}: StageContentProps) {
  const [editingReviewId, setEditingReviewId] = useState('')
  const [editText, setEditText] = useState('')
  const [busyAction, setBusyAction] = useState(false)

  if (stage === 1) {
    return (
      <div className="mt-8 space-y-4">
        {reviews.length === 0 ? (
          <EmptyStageState text="هنوز ارزیابی مفاهیم برای این نسخه ثبت نشده است." />
        ) : (
          reviews.map((review) => (
            <article
              key={review.review_id}
              className="rounded-2xl border border-slate-200 bg-white p-5"
            >
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <p className="text-xs font-semibold text-slate-400">
                    {review.source_key}
                  </p>
                  <h2 className="mt-1 font-bold leading-7 text-slate-900">
                    {review.original_concept_text}
                  </h2>
                </div>
                <span className="w-fit rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600">
                  {review.researcher_decision === 'pending'
                    ? 'در انتظار داوری'
                    : review.researcher_decision}
                </span>
              </div>

              {review.evidence.length > 0 ? (
                <div className="mt-4 rounded-xl border border-sky-100 bg-sky-50/60 p-4">
                  <p className="text-xs font-bold text-sky-800">شواهد منبع</p>
                  <div className="mt-2 space-y-2">
                    {review.evidence.map((item) => (
                      <p key={item.passage_id} className="text-sm leading-7 text-slate-700">
                        «{item.evidence_text}»
                      </p>
                    ))}
                  </div>
                </div>
              ) : null}

              {review.ai_assessment &&
              Object.keys(review.ai_assessment).length > 0 ? (
                <div className="mt-4 rounded-xl bg-slate-50 p-4">
                  <p className="text-xs font-bold text-slate-700">پیشنهاد هوش مصنوعی</p>
                  <pre className="mt-2 whitespace-pre-wrap text-sm leading-7 text-slate-600">
                    {JSON.stringify(review.ai_assessment, null, 2)}
                  </pre>
                </div>
              ) : null}

              {editingReviewId === review.review_id ? (
                <div className="mt-4">
                  <textarea
                    value={editText}
                    onChange={(event) => setEditText(event.target.value)}
                    className="w-full rounded-xl border border-slate-300 px-3 py-3 text-sm"
                    rows={3}
                  />
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      onClick={async () => {
                        setBusyAction(true)
                        await decideReview(review.review_id, 'modified', editText)
                        setBusyAction(false)
                        setEditingReviewId('')
                      }}
                      className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white"
                    >
                      ذخیره اصلاح
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingReviewId('')}
                      className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    >
                      انصراف
                    </button>
                  </div>
                </div>
              ) : (
                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void decideReview(review.review_id, 'accepted_original')}
                    className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-bold text-white"
                  >
                    تایید اصلی
                  </button>
                  {typeof review.ai_assessment?.suggested_concept_text === 'string' ? (
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() =>
                        void decideReview(
                          review.review_id,
                          'accepted_ai_suggestion',
                          String(review.ai_assessment.suggested_concept_text),
                        )
                      }
                      className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white"
                    >
                      تایید پیشنهاد هوش مصنوعی
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => {
                      setEditingReviewId(review.review_id)
                      setEditText(review.original_concept_text)
                    }}
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold"
                  >
                    اصلاح
                  </button>
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void decideReview(review.review_id, 'rejected')}
                    className="rounded-lg border border-red-200 px-3 py-2 text-sm font-semibold text-red-700"
                  >
                    رد
                  </button>
                </div>
              )}
            </article>
          ))
        )}
        {selectedVersionId ? (
          <button
            type="button"
            onClick={() => void approveVersion()}
            className="mt-2 inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-bold text-white"
          >
            <CheckCircle2 size={17} />
            تایید نسخه مرحله ۱
          </button>
        ) : null}
      </div>
    )
  }

  if (stage === 2) {
    return (
      <div className="mt-8">
        {!axial ? (
          <EmptyStageState text="پیشنهاد کدگذاری محوری برای این نسخه ثبت نشده است." />
        ) : (
          <div className="space-y-4">
            <article className="rounded-2xl border border-slate-200 bg-white p-5">
              <p className="text-xs font-bold text-slate-400">پدیده محوری پیشنهادی</p>
              <h2 className="mt-2 text-lg font-bold text-slate-900">
                {axial.central_phenomenon || axial.approved_central_phenomenon}
              </h2>
            </article>
            {axial.categories.map((category) => (
              <article
                key={category.category_id}
                className="rounded-2xl border border-slate-200 bg-white p-5"
              >
                <div className="flex justify-between gap-3">
                  <div>
                    <p className="text-xs font-bold text-brand-700">
                      {category.category_type}
                    </p>
                    <h3 className="mt-1 font-bold text-slate-900">
                      {category.approved_text || category.proposed_text}
                    </h3>
                  </div>
                  <span className="h-fit rounded-full bg-slate-100 px-3 py-1 text-xs">
                    {category.researcher_decision}
                  </span>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    )
  }

  if (stage === 3) {
    const repositoryNames: Record<string, string> = {
      causal_conditions: 'شرایط علی',
      context: 'شرایط زمینه‌ای',
      intervening_conditions: 'شرایط مداخله‌گر',
      action_interaction: 'راهبردهای کنش و تعامل',
      consequences: 'پیامدها',
    }
    return (
      <div className="mt-8 grid gap-4 lg:grid-cols-2">
        {Object.entries(repositoryNames).map(([type, title]) => (
          <article key={type} className="rounded-2xl border border-slate-200 bg-white p-5">
            <h2 className="font-bold text-slate-900">{title}</h2>
            {(repositories[type] || []).length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">موردی ثبت نشده است.</p>
            ) : (
              <div className="mt-3 space-y-2">
                {(repositories[type] || []).map((item) => (
                  <div key={item.category_id} className="rounded-xl bg-slate-50 p-3">
                    <p className="text-sm font-semibold text-slate-800">
                      {item.repository_text}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </article>
        ))}
      </div>
    )
  }

  if (stage === 4) {
    return (
      <div className="mt-8 space-y-5">
        {categories.length === 0 ? (
          <EmptyStageState text="مقوله‌ای برای این نسخه ثبت نشده است." />
        ) : (
          categories.map((category) => (
            <article
              key={category.id}
              className="rounded-2xl border border-slate-200 bg-white p-5"
            >
              <p className="text-xs font-bold text-brand-700">{category.item_type}</p>
              <h2 className="mt-1 font-bold text-slate-900">
                {category.approved_name || category.name}
              </h2>
              {category.approved_description || category.description ? (
                <p className="mt-2 text-sm leading-7 text-slate-600">
                  {category.approved_description || category.description}
                </p>
              ) : null}
            </article>
          ))
        )}
        {merges.length > 0 ? (
          <section className="rounded-2xl border border-amber-200 bg-amber-50 p-5">
            <h2 className="font-bold text-amber-900">پیشنهادهای ادغام</h2>
            {merges.map((merge) => (
              <p key={merge.id} className="mt-2 text-sm text-amber-800">
                {merge.rationale}
              </p>
            ))}
          </section>
        ) : null}
      </div>
    )
  }

  return (
    <div className="mt-8">
      {models.length === 0 ? (
        <EmptyStageState text="مدل نظری برای این نسخه ثبت نشده است." />
      ) : (
        <div className="space-y-4">
          {models.map((model) => (
            <article
              key={model.id}
              className="rounded-2xl border border-slate-200 bg-white p-5"
            >
              <div className="flex items-center justify-between">
                <h2 className="font-bold text-slate-900">
                  مدل نظری نسخه {model.version_number}
                </h2>
                <span className="rounded-full bg-slate-100 px-3 py-1 text-xs">
                  {model.status}
                </span>
              </div>
              {model.mermaid_source ? (
                <pre className="mt-4 max-h-64 overflow-auto rounded-xl bg-slate-950 p-4 text-xs text-slate-100">
                  {model.mermaid_source}
                </pre>
              ) : null}
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

function EmptyStageState({ text }: { text: string }) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
      {text}
    </div>
  )
}

export default function StageWorkspacePage() {
  const { projectId = '', stageNumber = '1' } = useParams()
  const stage = Number(stageNumber)
  const [interviews, setInterviews] = useState<Interview[]>([])
  const [selectedInterviewId, setSelectedInterviewId] = useState('')
  const [versions, setVersions] = useState<StageVersion[]>([])
  const [selectedVersionId, setSelectedVersionId] = useState('')
  const [reviews, setReviews] = useState<ConceptReview[]>([])
  const [axial, setAxial] = useState<AxialProposal | null>(null)
  const [repositories, setRepositories] = useState<
    Record<string, ParadigmRepositoryItem[]>
  >({})
  const [categories, setCategories] = useState<CategoryDevelopmentItem[]>([])
  const [merges, setMerges] = useState<MergeProposal[]>([])
  const [models, setModels] = useState<TheoreticalModel[]>([])
  const [jobId, setJobId] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const loadVersionsForInterview = async (
    interviewId: string,
    preserveVersionId = selectedVersionId,
  ) => {
    const scopeKey =
      stage === 1 || stage === 2
        ? interviewId
          ? `interview:${interviewId}`
          : undefined
        : undefined
    const versionResult = await stagesApi.versions(
      projectId,
      stage,
      scopeKey,
    )
    setVersions(versionResult)
    const nextVersionId = versionResult.some(
      (version) => version.id === preserveVersionId,
    )
      ? preserveVersionId
      : versionResult[0]?.id || ''
    setSelectedVersionId(nextVersionId)
    return versionResult
  }

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const interviewResult = await interviewsApi.list(projectId)
      setInterviews(interviewResult)
      const activeInterviewId = interviewResult.some(
        (interview) => interview.id === selectedInterviewId,
      )
        ? selectedInterviewId
        : interviewResult[0]?.id || ''
      setSelectedInterviewId(activeInterviewId)
      const versionResult = await loadVersionsForInterview(activeInterviewId)
      const activeVersion = versionResult.find(
        (version) => version.id === selectedVersionId,
      ) || versionResult[0]
      if (activeVersion) {
        await loadStageContent(projectId, stage, activeVersion.id)
      }
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'بارگذاری مرحله ممکن نبود')
    } finally {
      setLoading(false)
    }
  }

  const loadStageContent = async (
    projectIdValue: string,
    stageNumber: number,
    versionId: string,
  ) => {
    if (stageNumber === 1) {
      setReviews(await stage1Api.reviews(projectIdValue, versionId))
    }
    if (stageNumber === 2) {
      try {
        setAxial(await stage2Api.get(projectIdValue, versionId))
      } catch {
        setAxial(null)
      }
    }
    if (stageNumber === 3) {
      const result = await stage3Api.repositories(projectIdValue, versionId)
      setRepositories(result.repositories)
    }
    if (stageNumber === 4) {
      const [categoryResult, mergeResult] = await Promise.all([
        stage4Api.categories(projectIdValue, versionId),
        stage4Api.merges(projectIdValue, versionId),
      ])
      setCategories(categoryResult.items)
      setMerges(mergeResult.items)
    }
    if (stageNumber === 5) {
      setModels(await stage5Api.models(projectIdValue, versionId))
    }
  }

  useEffect(() => {
    void load()
  }, [projectId, stage])

  useEffect(() => {
    if (!selectedVersionId) return
    void loadStageContent(projectId, stage, selectedVersionId)
  }, [selectedVersionId, stage, projectId])

  useEffect(() => {
    if (!jobId) return
    const timer = window.setInterval(async () => {
      try {
        const result = await jobsApi.get(projectId, jobId)
        if (
          result.progress.completed === result.progress.total &&
          result.progress.failed === 0
        ) {
          window.clearInterval(timer)
          await loadStageContent(projectId, stage, selectedVersionId)
        }
      } catch {
        // Keep the existing job state visible.
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [jobId, projectId, stage, selectedVersionId])

  const createVersion = async () => {
    if (!interviews.length && stage !== 4 && stage !== 5) {
      setError('برای این مرحله ابتدا باید یک مصاحبه در پروژه وجود داشته باشد.')
      return
    }
    if ((stage === 1 || stage === 2) && !selectedInterviewId) {
      setError('ابتدا یک مصاحبه را انتخاب کنید.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const payload: Record<string, unknown> = {
        scope_key:
          stage === 4 || stage === 5
            ? 'project'
            : `interview:${selectedInterviewId}`,
        input_version_ids: [],
        output_data: {},
        created_by: 'researcher',
      }
      await stagesApi.createVersion(projectId, stage, payload)
      await loadVersionsForInterview(selectedInterviewId, '')
    } catch (createError) {
      setError(createError instanceof Error ? createError.message : 'ایجاد نسخه ممکن نبود')
    } finally {
      setBusy(false)
    }
  }

  const startJob = async () => {
    if (stage !== 1 && !selectedVersionId) {
      setError('ابتدا یک نسخه ایجاد کنید.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      let stageVersionId = selectedVersionId
      const interviewId =
        selectedInterviewId ||
        interviews[0]?.id ||
        '00000000-0000-0000-0000-000000000000'

      if (stage === 1) {
        if (!selectedInterviewId) {
          throw new Error('ابتدا یک مصاحبه را انتخاب کنید.')
        }

        const [analysisInput, aiSettings] = await Promise.all([
          stage1Api.analysisInput(projectId, selectedInterviewId),
          aiSettingsApi.get(),
        ])

        if (
          !aiSettings.configured ||
          !aiSettings.has_api_key ||
          !aiSettings.provider ||
          !aiSettings.model
        ) {
          throw new Error('تنظیمات ارائه‌دهنده هوش مصنوعی کامل نیست؛ ابتدا تنظیمات سراسری را بررسی کنید.')
        }
        if (analysisInput.summary.passages_count === 0) {
          throw new Error('برای این مصاحبه متن یا بند منبع ثبت نشده است.')
        }
        if (analysisInput.summary.concepts_count === 0) {
          throw new Error('برای این مصاحبه هنوز مفهومی ثبت نشده است.')
        }
        if (analysisInput.summary.concepts_without_evidence > 0) {
          throw new Error('برخی مفاهیم این مصاحبه شاهد منبع ندارند و قابل ارزیابی نیستند.')
        }

        const scopeKey = `interview:${selectedInterviewId}`
        const scopedVersions = await stagesApi.versions(
          projectId,
          stage,
          scopeKey,
        )
        const processableVersion = scopedVersions.find(
          (version) =>
            version.status === 'draft' || version.status === 'under_review',
        )
        const version =
          processableVersion ||
          (await stagesApi.createVersion(projectId, stage, {
            scope_key: scopeKey,
            input_version_ids: [],
            output_data: {},
            created_by: 'researcher',
          }))
        stageVersionId = version.id
        setVersions(
          processableVersion
            ? scopedVersions
            : [version, ...scopedVersions],
        )
        setSelectedVersionId(version.id)
      }

      if (!stageVersionId) {
        throw new Error('ابتدا یک نسخه برای این مرحله ایجاد کنید.')
      }

      const created = await jobsApi.create(projectId, {
        stage_version_id: stageVersionId,
        interview_id: interviewId,
        batch_size: 10,
        actor: 'researcher',
      })
      setJobId(String(created.job_id))
      await jobsApi.run(projectId, String(created.job_id))
    } catch (jobError) {
      setError(jobError instanceof Error ? jobError.message : 'شروع پردازش ممکن نبود')
    } finally {
      setBusy(false)
    }
  }

  const decideReview = async (
    reviewId: string,
    decision: string,
    approvedText?: string,
  ) => {
    await stage1Api.decideReview(projectId, reviewId, {
      decision,
      approved_concept_text: approvedText,
      researcher: 'researcher',
    })
    await loadStageContent(projectId, stage, selectedVersionId)
  }

  const approveVersion = async () => {
    if (!selectedVersionId) return
    await stage1Api.approveVersion(projectId, selectedVersionId, {
      researcher: 'researcher',
    })
    await load()
  }

  return (
    <main className="min-h-screen bg-slate-50 text-slate-900" dir="rtl">
      <AppHeader />
      <div className="mx-auto max-w-7xl px-5 py-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-bold text-brand-700">مرحله {String(stage).padStart(2, '0')}</p>
            <h1 className="mt-1 text-2xl font-bold text-slate-950">
              {STAGE_TITLES[stage]}
            </h1>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void createVersion()}
              disabled={busy}
              className="rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700"
            >
              ایجاد نسخه
            </button>
            <button
              type="button"
              onClick={() => void startJob()}
              disabled={
                busy ||
                (stage === 1 ? !selectedInterviewId : !selectedVersionId)
              }
              className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
            >
              {busy ? <LoaderCircle size={17} className="animate-spin" /> : <Play size={17} />}
              شروع تحلیل
            </button>
          </div>
        </div>

        {error ? (
          <div className="mt-5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
            {error}
          </div>
        ) : null}

        {(stage === 1 || stage === 2) && (
          <div className="mt-5">
            <label className="text-sm font-semibold text-slate-700">مصاحبه</label>
            <select
              value={selectedInterviewId}
              onChange={(event) => {
                const interviewId = event.target.value
                setSelectedInterviewId(interviewId)
                setSelectedVersionId('')
                setError(null)
                void loadVersionsForInterview(interviewId, '').catch(
                  (loadError) => {
                    setError(
                      loadError instanceof Error
                        ? loadError.message
                        : 'بارگذاری نسخه‌های مصاحبه ممکن نبود',
                    )
                  },
                )
              }}
              className="mt-2 w-full max-w-md rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
            >
              {interviews.map((interview) => (
                <option key={interview.id} value={interview.id}>
                  {interview.title || interview.interview_code}
                </option>
              ))}
            </select>
            {interviews.length === 0 ? (
              <p className="mt-2 text-sm text-amber-700">
                برای شروع تحلیل، ابتدا باید مصاحبه‌ای به این پروژه اضافه شود.
              </p>
            ) : null}
          </div>
        )}

        {versions.length > 0 ? (
          <div className="mt-5 flex items-center gap-3">
            <label className="text-sm font-semibold text-slate-700">نسخه</label>
            <select
              value={selectedVersionId}
              onChange={(event) => setSelectedVersionId(event.target.value)}
              className="rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm"
            >
              {versions.map((version) => (
                <option key={version.id} value={version.id}>
                  نسخه {version.version_number} — {version.status}
                </option>
              ))}
            </select>
          </div>
        ) : null}

        {jobId ? (
          <div className="mt-5 flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3">
            <span className="text-sm text-slate-600">
              شناسه پردازش: <b dir="ltr">{jobId}</b>
            </span>
            <button
              type="button"
              onClick={() => void jobsApi.pause(projectId, jobId)}
              className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 text-sm"
            >
              <Pause size={15} /> توقف
            </button>
            <button
              type="button"
              onClick={() => void jobsApi.resume(projectId, jobId)}
              className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 text-sm"
            >
              <Play size={15} /> ادامه
            </button>
            <button
              type="button"
              onClick={() => void jobsApi.cancel(projectId, jobId)}
              className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-3 py-2 text-sm text-red-700"
            >
              <Square size={15} /> لغو
            </button>
          </div>
        ) : null}

        {loading ? (
          <div className="mt-8 flex items-center gap-2 text-slate-500">
            <LoaderCircle size={18} className="animate-spin" />
            در حال بارگذاری...
          </div>
        ) : (
          <StageContent
            stage={stage}
            reviews={reviews}
            axial={axial}
            repositories={repositories}
            categories={categories}
            merges={merges}
            models={models}
            selectedVersionId={selectedVersionId}
            decideReview={decideReview}
            approveVersion={approveVersion}
          />
        )}
      </div>
    </main>
  )
}
