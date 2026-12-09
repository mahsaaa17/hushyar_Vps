import { useCallback, useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import {
  CheckCircle2,
  LoaderCircle,
  Play,
  Square,
  Pause,
} from 'lucide-react'
import AppHeader from '../components/AppHeader'
import Stage1AuditReport from './Stage1AuditReport'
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
import {
  toParadigmPersian,
  toParadigmStandard,
} from '../constants/paradigm'
import type {
  AnalysisJobResponse,
  AxialProposal,
  CategoryDevelopmentItem,
  ConceptReview,
  Interview,
  MergeProposal,
  ParadigmRepositoryItem,
  Stage1ReviewBundle,
  Stage1ReviewResult,
  Stage2InputPreview,
  StageVersion,
  TheoreticalModel,
  Stage1ReviewBundles,
  Stage1ManualPreview,
  Stage1ManualResults,
} from '../types/project'

const STAGE_TITLES: Record<number, string> = {
  1: 'بازبینی مفاهیم و کدهای اولیه',
  2: 'کدگذاری محوری و مدل پارادایمی',
  3: 'مخازن پارادایمی',
  4: 'توسعه مقوله‌ها و زیرمقوله‌ها',
  5: 'یکپارچه‌سازی نظری و مدل نهایی',
}

const MANUAL_REVIEW_STATUS_LABELS: Record<string, string> = {
  unchanged: 'بدون تغییر',
  suggested: 'پیشنهاد اصلاح',
  unsure: 'نامطمئن؛ نیازمند بررسی',
  not_reviewed: 'در انتظار ارزیابی',
  needs_review: 'نیازمند بازبینی',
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
    payload: Record<string, unknown>,
  ) => Promise<void>
  decideAxialProposal: (
    decision: string,
    approvedValue?: string,
  ) => Promise<void>
  decideAxialText: (
    itemId: string,
    decision: string,
    approvedText?: string,
  ) => Promise<void>
  decideAxialClassification: (
    itemId: string,
    decision: string,
    approvedCategoryType?: string,
  ) => Promise<void>
  decideAxialUnassigned: (
    unassignedId: string,
    decision: string,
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
  decideAxialProposal,
  decideAxialText,
  decideAxialClassification,
  decideAxialUnassigned,
  approveVersion,
}: StageContentProps) {
  const [editingReviewId, setEditingReviewId] = useState('')
  const [editText, setEditText] = useState('')
  const [editingParadigmReviewId, setEditingParadigmReviewId] = useState('')
  const [editCategory, setEditCategory] = useState('causal_conditions')
  const [editingAxialItemId, setEditingAxialItemId] = useState('')
  const [editAxialText, setEditAxialText] = useState('')
  const [editingAxialClassificationId, setEditingAxialClassificationId] = useState('')
  const [editAxialClassification, setEditAxialClassification] = useState('')
  const [editingCentralPhenomenon, setEditingCentralPhenomenon] = useState(false)
  const [editCentralPhenomenon, setEditCentralPhenomenon] = useState('')
  const [busyAction, setBusyAction] = useState(false)

  if (stage === 1) {
    return (
      <Stage1AuditReport
        reviews={reviews}
        selectedVersionId={selectedVersionId}
        decideReview={decideReview}
        approveVersion={approveVersion}
      />
    )
  }

  if (stage === 1) {
    const categoryLabels: Record<string, string> = {
      causal_conditions: 'شرایط علی',
      context: 'شرایط زمینه‌ای',
      intervening_conditions: 'شرایط مداخله‌گر',
      action_interaction: 'راهبردهای کنش و تعامل',
      consequences: 'پیامدها',
    }
    const decisionLabels: Record<string, string> = {
      pending: 'در انتظار تصمیم پژوهشگر',
      approved_original: 'پژوهشگر: تأیید مقدار اصلی',
      accepted_suggestion: 'پژوهشگر: پذیرش پیشنهاد هوش مصنوعی',
      modified: 'پژوهشگر: ویرایش و تأیید',
      rejected_suggestion: 'پژوهشگر: رد پیشنهاد و حفظ مقدار اصلی',
      researcher_review_required: 'نیازمند بررسی بیشتر پژوهشگر',
    }
    const aiStatusLabels: Record<string, string> = {
      approved_unchanged: 'پیشنهاد هوش مصنوعی: بدون تغییر تأیید شود',
      needs_revision: 'پیشنهاد هوش مصنوعی: نیازمند اصلاح',
      researcher_review_required: 'پیشنهاد هوش مصنوعی: شواهد برای تصمیم کافی نیست',
    }
    return (
      <div className="mt-8 space-y-4">
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5" aria-label="آمار مستقل ارزیابی‌های هوش مصنوعی">
          {[
            ['مفاهیم ارزیابی‌شده توسط هوش مصنوعی', reviews.filter((review) => review.ai_formulation_status && review.ai_paradigm_status).length],
            ['صورت‌بندی تأییدشده بدون تغییر', reviews.filter((review) => review.ai_formulation_status === 'approved_unchanged').length],
            ['صورت‌بندی نیازمند اصلاح', reviews.filter((review) => review.ai_formulation_status === 'needs_revision').length],
            ['طبقه‌بندی پارادایمی تأییدشده', reviews.filter((review) => review.ai_paradigm_status === 'approved_unchanged').length],
            ['طبقه‌بندی نیازمند اصلاح', reviews.filter((review) => review.ai_paradigm_status === 'needs_revision').length],
          ].map(([label, count]) => (
            <div key={label} className="rounded-xl border border-slate-200 bg-white p-3">
              <p className="text-xs text-slate-500">{label}</p>
              <p className="mt-1 text-lg font-bold text-slate-900">{count}</p>
            </div>
          ))}
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
            <p className="text-xs text-amber-800">طبقه‌بندی نیازمند بررسی پژوهشگر</p>
            <p className="mt-1 text-lg font-bold text-amber-900">
              {reviews.filter((review) => review.ai_paradigm_status === 'researcher_review_required').length}
            </p>
          </div>
        </section>
        {reviews.length === 0 ? (
          <EmptyStageState text="هنوز ارزیابی مفاهیم برای این نسخه ثبت نشده است." />
        ) : (
          reviews.map((review) => {
            const reviewId = review.review_id || review.concept_id
            return (
            <article
              key={reviewId}
              className="rounded-2xl border border-slate-200 bg-white p-5"
            >
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <p className="text-xs font-semibold text-slate-400">
                    مصاحبه <span dir="ltr">{review.interview_id}</span> · مفهوم {review.sequence_no} · شناسه: <span dir="ltr">{review.concept_id}</span>
                  </p>
                  <h2 className="mt-1 font-bold leading-7 text-slate-900">
                    {review.original_concept_text}
                  </h2>
                </div>
                <span className="w-fit rounded-full bg-slate-100 px-3 py-1 text-xs font-bold text-slate-600">
                  {review.overall_review_status === 'researcher_approved'
                    ? 'نتیجه نهایی با تأیید پژوهشگر'
                    : review.overall_review_status === 'researcher_review_required'
                      ? 'نیازمند بررسی بیشتر پژوهشگر'
                      : 'تصمیم پژوهشگر در انتظار است'}
                </span>
              </div>
              {review.evidence.length > 0 ? (
                <div className="mt-4 rounded-xl border border-sky-100 bg-sky-50/60 p-4">
                  <p className="text-xs font-bold text-sky-800">شواهد منبع</p>
                  <div className="mt-2 space-y-2">
                    {review.evidence.map((item) => (
                      <div key={item.passage_id} className="text-sm leading-7 text-slate-700">
                        <p className="text-xs text-slate-500">
                          بند {item.source_key} · <span dir="ltr">{item.passage_id}</span>
                        </p>
                        <p className="mt-1">{item.passage_text}</p>
                        <p className="mt-1 font-semibold">بخش مرتبط: «{item.evidence_text}»</p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              <section className="mt-4 rounded-xl border border-violet-100 bg-violet-50/50 p-4">
                <h3 className="font-bold text-slate-900">ارزیابی صورت‌بندی مفهوم</h3>
                <p className="mt-1 text-sm font-semibold text-violet-800">
                  {review.ai_formulation_status ? aiStatusLabels[review.ai_formulation_status] : 'هنوز ارزیابی هوش مصنوعی ثبت نشده است'}
                </p>
                {review.ai_formulation_suggestion ? (
                  <p className="mt-2 text-sm leading-7 text-slate-700">
                    پیشنهاد: <b>{review.ai_formulation_suggestion}</b>
                  </p>
                ) : null}
                {review.ai_formulation_reasoning ? (
                  <p className="mt-2 text-sm leading-7 text-slate-600">{review.ai_formulation_reasoning}</p>
                ) : null}
                <p className="mt-3 text-sm font-semibold text-emerald-800">
                  {decisionLabels[review.formulation_decision] || 'وضعیت پژوهشگر نامشخص'}
                </p>
                {review.formulation_reviewed_at ? (
                  <p className="mt-1 text-xs text-emerald-700">
                    ثبت توسط {review.formulation_reviewed_by} · {new Date(review.formulation_reviewed_at).toLocaleString('fa-IR')}
                  </p>
                ) : null}
                {review.formulation_decision !== 'pending' ? (
                  <p className="mt-1 text-sm text-emerald-900">
                    صورت‌بندی نهایی پژوهشگر: {review.approved_concept_text}
                  </p>
                ) : null}
                {editingReviewId === reviewId ? (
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
                        try {
                          await decideReview(reviewId, {
                            dimension: 'formulation',
                            decision: 'modified',
                            approved_concept_text: editText,
                            researcher: 'researcher',
                          })
                          setEditingReviewId('')
                        } finally {
                          setBusyAction(false)
                        }
                      }}
                      disabled={busyAction}
                      className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white"
                    >
                      ذخیره صورت‌بندی نهایی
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
                ) : null}
                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void decideReview(reviewId, {
                      dimension: 'formulation',
                      decision: 'approved_original',
                      researcher: 'researcher',
                    })}
                    className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-bold text-white"
                  >
                    تأیید صورت‌بندی اصلی
                  </button>
                  {review.ai_formulation_suggestion ? (
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={() => void decideReview(reviewId, {
                        dimension: 'formulation',
                        decision: 'accepted_suggestion',
                        researcher: 'researcher',
                      })}
                      className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white"
                    >
                      پذیرش پیشنهاد صورت‌بندی
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => {
                      setEditingReviewId(reviewId)
                      setEditText(review.original_concept_text)
                    }}
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold"
                  >
                    ویرایش صورت‌بندی
                  </button>
                </div>
                {review.ai_formulation_suggestion ? (
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void decideReview(reviewId, {
                      dimension: 'formulation',
                      decision: 'rejected_suggestion',
                      researcher: 'researcher',
                    })}
                    className="mt-2 rounded-lg border border-red-200 px-3 py-2 text-sm font-semibold text-red-700"
                  >
                    رد پیشنهاد و حفظ صورت‌بندی اصلی
                  </button>
                ) : null}
              </section>

              <section className="mt-4 rounded-xl border border-amber-100 bg-amber-50/50 p-4">
                <h3 className="font-bold text-slate-900">ارزیابی مستقل طبقه‌بندی پارادایمی</h3>
                <p className="mt-1 text-sm text-slate-700">
                  طبقه‌بندی اصلی:{' '}
                  {review.original_paradigm_categories.length
                    ? review.original_paradigm_categories.map((item) => item.category).join('، ')
                    : 'ثبت نشده'}
                </p>
                <p className="mt-1 text-sm font-semibold text-amber-800">
                  {review.ai_paradigm_status ? aiStatusLabels[review.ai_paradigm_status] : 'هنوز ارزیابی هوش مصنوعی ثبت نشده است'}
                </p>
                {review.ai_paradigm_suggestion ? (
                  <p className="mt-2 text-sm text-slate-700">
                    طبقه‌بندی پیشنهادی: <b>{categoryLabels[review.ai_paradigm_suggestion] || review.ai_paradigm_suggestion}</b>
                  </p>
                ) : null}
                {review.ai_paradigm_reasoning ? (
                  <p className="mt-2 text-sm leading-7 text-slate-600">{review.ai_paradigm_reasoning}</p>
                ) : null}
                {review.evidence_quote ? (
                  <blockquote className="mt-3 border-r-2 border-sky-500 pr-3 text-sm leading-7 text-slate-700">
                    نقل‌قول دقیق منبع (بند <span dir="ltr">{review.evidence_passage_id}</span>): «{review.evidence_quote}»
                  </blockquote>
                ) : (
                  <p className="mt-3 text-sm text-amber-800">
                    نقل‌قول قابل اتکا در دسترس نیست؛ {review.evidence_reasoning || 'بررسی پژوهشگر لازم است.'}
                  </p>
                )}
                <p className="mt-3 text-sm font-semibold text-emerald-800">
                  {decisionLabels[review.paradigm_decision] || 'وضعیت پژوهشگر نامشخص'}
                </p>
                {review.paradigm_reviewed_at ? (
                  <p className="mt-1 text-xs text-emerald-700">
                    ثبت توسط {review.paradigm_reviewed_by} · {new Date(review.paradigm_reviewed_at).toLocaleString('fa-IR')}
                  </p>
                ) : null}
                {review.approved_paradigm_category ? (
                  <p className="mt-1 text-sm text-emerald-900">
                    طبقه‌بندی نهایی پژوهشگر: {categoryLabels[review.approved_paradigm_category] || review.approved_paradigm_category}
                  </p>
                ) : null}
                {editingParadigmReviewId === reviewId ? (
                  <div className="mt-3 flex flex-wrap gap-2">
                    <select
                      aria-label="طبقه‌بندی نهایی پارادایمی"
                      value={editCategory}
                      onChange={(event) => setEditCategory(event.target.value)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                    >
                      {Object.entries(categoryLabels).map(([key, label]) => (
                        <option key={key} value={key}>{label}</option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={busyAction}
                      onClick={async () => {
                        setBusyAction(true)
                        try {
                          await decideReview(reviewId, {
                            dimension: 'paradigm',
                            decision: 'modified',
                            approved_paradigm_category: editCategory,
                            researcher: 'researcher',
                          })
                          setEditingParadigmReviewId('')
                        } finally {
                          setBusyAction(false)
                        }
                      }}
                      className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white"
                    >
                      ذخیره طبقه‌بندی نهایی
                    </button>
                  </div>
                ) : null}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void decideReview(reviewId, {
                      dimension: 'paradigm',
                      decision: 'approved_original',
                      researcher: 'researcher',
                    })}
                    className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-bold text-white"
                  >
                    تأیید طبقه‌بندی اصلی
                  </button>
                  {review.ai_paradigm_suggestion ? (
                    <>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void decideReview(reviewId, {
                          dimension: 'paradigm',
                          decision: 'accepted_suggestion',
                          researcher: 'researcher',
                        })}
                        className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white"
                      >
                        پذیرش طبقه‌بندی پیشنهادی
                      </button>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void decideReview(reviewId, {
                          dimension: 'paradigm',
                          decision: 'rejected_suggestion',
                          researcher: 'researcher',
                        })}
                        className="rounded-lg border border-red-200 px-3 py-2 text-sm font-semibold text-red-700"
                      >
                        رد پیشنهاد و حفظ طبقه‌بندی اصلی
                      </button>
                    </>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => {
                      setEditingParadigmReviewId(reviewId)
                      setEditCategory(review.ai_paradigm_suggestion || 'causal_conditions')
                    }}
                    className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold"
                  >
                    انتخاب یا ویرایش طبقه‌بندی
                  </button>
                  <button
                    type="button"
                    disabled={busyAction}
                    onClick={() => void decideReview(reviewId, {
                      dimension: 'paradigm',
                      decision: 'researcher_review_required',
                      researcher: 'researcher',
                    })}
                    className="rounded-lg border border-amber-300 px-3 py-2 text-sm font-semibold text-amber-900"
                  >
                    نیازمند بررسی بیشتر
                  </button>
                </div>
              </section>

            </article>
            )
          })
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
    const categoryLabels: Record<string, string> = {
      causal_conditions: 'شرایط علی',
      context: 'شرایط زمینه‌ای',
      intervening_conditions: 'شرایط مداخله‌گر',
      action_interaction: 'راهبردهای کنش و تعامل',
      consequences: 'پیامدها',
    }
    const itemLabels: Record<string, string> = {
      category: 'مقوله',
      subcategory: 'زیرمقوله',
      property: 'ویژگی',
      dimension: 'بُعد',
    }
    const decisionLabels: Record<string, string> = {
      pending: 'در انتظار تصمیم پژوهشگر',
      accepted: 'پذیرفته‌شده',
      modified: 'ویرایش و تأییدشده',
      needs_discussion: 'نیازمند بررسی بیشتر',
      rejected: 'ردشده',
    }
    const aiStatusLabels: Record<string, string> = {
      acceptable: 'پیشنهاد قابل اتکا؛ نیازمند تصمیم پژوهشگر',
      needs_revision: 'پیشنهاد نیازمند اصلاح',
      uncertain: 'نامشخص؛ نیازمند بررسی پژوهشگر',
      pending: 'ارزیابی ثبت‌نشده',
    }

    return (
      <div className="mt-8 space-y-5">
        {!axial ? (
          <EmptyStageState text="برای این نسخه هنوز پیشنهاد تحلیل محوری ثبت نشده است. پیش از اجرا، مفاهیم و کدهای ورودی تأییدشده را بررسی کنید." />
        ) : (
          <>
            <section className="rounded-2xl border border-slate-200 bg-white p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-bold text-brand-700">
                    پدیده محوری پیشنهادی هوش مصنوعی
                  </p>
                  {editingCentralPhenomenon ? (
                    <textarea
                      value={editCentralPhenomenon}
                      onChange={(event) => setEditCentralPhenomenon(event.target.value)}
                      className="mt-2 min-h-20 w-full rounded-lg border border-slate-300 p-3 text-sm"
                    />
                  ) : (
                    <h2 className="mt-2 text-lg font-bold text-slate-900">
                      {axial.approved_central_phenomenon || axial.central_phenomenon}
                    </h2>
                  )}
                  <p className="mt-2 text-sm text-slate-600">
                    تصمیم پژوهشگر: {decisionLabels[axial.researcher_decision] || axial.researcher_decision}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {editingCentralPhenomenon ? (
                    <>
                      <button
                        type="button"
                        disabled={busyAction || !editCentralPhenomenon.trim()}
                        onClick={async () => {
                          setBusyAction(true)
                          await decideAxialProposal('modified', editCentralPhenomenon)
                          setBusyAction(false)
                          setEditingCentralPhenomenon(false)
                        }}
                        className="rounded-lg bg-emerald-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"
                      >
                        ذخیره و تأیید ویرایش
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingCentralPhenomenon(false)}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      >
                        انصراف
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        disabled={busyAction}
                        onClick={() => void decideAxialProposal('accepted')}
                        className="rounded-lg bg-emerald-700 px-3 py-2 text-sm font-semibold text-white"
                      >
                        تأیید پدیده محوری
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditCentralPhenomenon(axial.central_phenomenon)
                          setEditingCentralPhenomenon(true)
                        }}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      >
                        ویرایش و تأیید
                      </button>
                      <button
                        type="button"
                        onClick={() => void decideAxialProposal('needs_discussion')}
                        className="rounded-lg border border-amber-300 px-3 py-2 text-sm text-amber-900"
                      >
                        نیازمند بررسی
                      </button>
                      <button
                        type="button"
                        onClick={() => void decideAxialProposal('rejected')}
                        className="rounded-lg border border-red-200 px-3 py-2 text-sm text-red-700"
                      >
                        رد پدیده پیشنهادی
                      </button>
                    </>
                  )}
                </div>
              </div>
              <details className="mt-4">
                <summary className="cursor-pointer text-sm font-semibold text-brand-700">
                  شواهد پدیده محوری
                </summary>
                <div className="mt-3 space-y-2">
                  {axial.evidence_links.map((rawEvidence, index) => {
                    const evidence = rawEvidence as Record<string, unknown>
                    return (
                      <blockquote
                        key={`${String(evidence.passage_id)}-${index}`}
                        className="border-r-2 border-brand-300 pr-3 text-xs leading-6 text-slate-700"
                      >
                        <p>{typeof evidence.evidence_quote === 'string' ? evidence.evidence_quote : 'نقل‌قول معتبر موجود نیست'}</p>
                        <p dir="ltr" className="text-slate-400">
                          passage: {String(evidence.passage_id || '—')}
                        </p>
                      </blockquote>
                    )
                  })}
                </div>
              </details>
              <div className="mt-4 grid gap-2 text-xs text-slate-600 sm:grid-cols-2">
                <p>مفاهیم منبع: {axial.source_concept_ids.length}</p>
                <p>کدهای تأییدشده در ورودی: {axial.source_code_ids.length}</p>
                <p>مقوله‌ها: {axial.summary.category_count}</p>
                <p>زیرمقوله‌ها: {axial.summary.subcategory_count}</p>
                <p>ویژگی‌ها: {axial.summary.property_count}</p>
                <p>ابعاد: {axial.summary.dimension_count}</p>
                <p>ورودی‌های تخصیص‌نیافته: {axial.summary.unassigned_count}</p>
                <p>
                  تصمیم‌های باز: {axial.summary.pending_item_decisions +
                    axial.summary.pending_paradigm_decisions +
                    axial.summary.pending_unassigned_decisions}
                </p>
              </div>
            </section>

            <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white">
              <table className="w-full min-w-[980px] border-collapse text-right text-sm">
                <thead className="bg-slate-100 text-slate-700">
                  <tr>
                    <th className="p-3">سطح</th>
                    <th className="p-3">مقوله / مفهوم پیشنهادی</th>
                    <th className="p-3">طبقه پارادایمی</th>
                    <th className="p-3">ارزیابی هوش مصنوعی</th>
                    <th className="p-3">تصمیم پژوهشگر</th>
                    <th className="p-3">مستندات و تصمیم‌ها</th>
                  </tr>
                </thead>
                <tbody>
                  {axial.categories.map((item) => {
                    const parentName = axial.categories.find(
                      (candidate) => candidate.category_id === item.parent_item_id,
                    )?.proposed_text
                    const isEditingText = editingAxialItemId === item.category_id
                    const isEditingClassification =
                      editingAxialClassificationId === item.category_id
                    return (
                      <tr key={item.category_id} className="border-t border-slate-200 align-top">
                        <td className="whitespace-nowrap p-3 font-semibold">
                          {itemLabels[item.item_type] || item.item_type}
                          {parentName ? (
                            <span className="mt-1 block max-w-36 truncate text-xs font-normal text-slate-500">
                              ذیل: {parentName}
                            </span>
                          ) : null}
                        </td>
                        <td className="min-w-56 p-3">
                          {isEditingText ? (
                            <textarea
                              value={editAxialText}
                              onChange={(event) => setEditAxialText(event.target.value)}
                              className="min-h-20 w-full rounded-lg border border-slate-300 p-2"
                            />
                          ) : (
                            <p className="font-semibold">{item.approved_text || item.proposed_text}</p>
                          )}
                          {item.description ? (
                            <p className="mt-1 text-xs leading-6 text-slate-600">
                              {item.description}
                            </p>
                          ) : null}
                          <p className="mt-2 text-xs text-slate-500">
                            شناسه مفاهیم: {item.source_concept_ids.join('، ')}
                          </p>
                        </td>
                        <td className="min-w-44 p-3">
                          {item.item_type !== 'category' ? (
                            <span className="text-slate-400">—</span>
                          ) : isEditingClassification ? (
                            <select
                              value={editAxialClassification}
                              onChange={(event) => setEditAxialClassification(event.target.value)}
                              className="w-full rounded-lg border border-slate-300 bg-white p-2"
                            >
                              {Object.entries(categoryLabels).map(([value, label]) => (
                                <option key={value} value={value}>{label}</option>
                              ))}
                            </select>
                          ) : (
                            <div>
                              <p>{categoryLabels[item.approved_category_type || item.category_type || ''] || 'نامشخص؛ نیازمند بررسی پژوهشگر'}</p>
                              <p className="mt-1 text-xs text-slate-500">
                                ارزیابی AI: {aiStatusLabels[item.paradigm_ai_status || 'pending']} · پژوهشگر: {item.paradigm_decision ? decisionLabels[item.paradigm_decision] : 'تصمیم مستقل ثبت‌نشده'}
                              </p>
                              {typeof item.paradigm_ai_assessment?.reasoning === 'string' ? (
                                <p className="mt-2 text-xs leading-6 text-slate-600">
                                  دلیل ارزیابی طبقه‌بندی: {item.paradigm_ai_assessment?.reasoning}
                                </p>
                              ) : null}
                            </div>
                          )}
                        </td>
                        <td className="p-3">
                          {aiStatusLabels[item.ai_status] || item.ai_status}
                          {item.paradigm_ai_status ? (
                            <p className="mt-1 text-xs text-slate-500">
                              ارزیابی طبقه‌بندی: {aiStatusLabels[item.paradigm_ai_status] || item.paradigm_ai_status}
                            </p>
                          ) : null}
                        </td>
                        <td className="p-3">
                          {decisionLabels[item.researcher_decision] || item.researcher_decision}
                        </td>
                        <td className="min-w-80 p-3">
                          <details>
                            <summary className="cursor-pointer font-semibold text-brand-700">
                              شواهد و بازبینی مستقل
                            </summary>
                            <div className="mt-3 space-y-2">
                              {item.evidence_links.map((rawEvidence, index) => {
                                const evidence = rawEvidence as Record<string, unknown>
                                return (
                                  <blockquote
                                    key={`${String(evidence.passage_id)}-${index}`}
                                    className="border-r-2 border-brand-300 pr-3 text-xs leading-6 text-slate-700"
                                  >
                                    <p>{typeof evidence.evidence_quote === 'string' ? evidence.evidence_quote : 'نقل‌قول معتبر موجود نیست'}</p>
                                    <p dir="ltr" className="mt-1 text-slate-400">
                                      passage: {String(evidence.passage_id || '—')}
                                    </p>
                                  </blockquote>
                                )
                              })}
                              <div className="flex flex-wrap gap-2 pt-2">
                                {isEditingText ? (
                                  <button
                                    type="button"
                                    disabled={busyAction || !editAxialText.trim()}
                                    onClick={async () => {
                                      setBusyAction(true)
                                      await decideAxialText(item.category_id, 'modified', editAxialText)
                                      setBusyAction(false)
                                      setEditingAxialItemId('')
                                    }}
                                    className="rounded-lg bg-emerald-700 px-2.5 py-1.5 text-xs text-white disabled:opacity-50"
                                  >
                                    ذخیره و تأیید متن
                                  </button>
                                ) : (
                                  <>
                                    <button
                                      type="button"
                                      disabled={busyAction}
                                      onClick={() => void decideAxialText(item.category_id, 'accepted')}
                                      className="rounded-lg bg-emerald-700 px-2.5 py-1.5 text-xs text-white"
                                    >
                                      تأیید متن
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setEditAxialText(item.proposed_text)
                                        setEditingAxialItemId(item.category_id)
                                      }}
                                      className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                                    >
                                      ویرایش متن
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => void decideAxialText(item.category_id, 'needs_discussion')}
                                      className="rounded-lg border border-amber-300 px-2.5 py-1.5 text-xs text-amber-900"
                                    >
                                      نیازمند بررسی متن
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => void decideAxialText(item.category_id, 'rejected')}
                                      className="rounded-lg border border-red-200 px-2.5 py-1.5 text-xs text-red-700"
                                    >
                                      رد متن
                                    </button>
                                  </>
                                )}
                                {item.item_type === 'category' ? (
                                  isEditingClassification ? (
                                    <button
                                      type="button"
                                      disabled={busyAction}
                                      onClick={async () => {
                                        setBusyAction(true)
                                        await decideAxialClassification(
                                          item.category_id,
                                          'modified',
                                          editAxialClassification,
                                        )
                                        setBusyAction(false)
                                        setEditingAxialClassificationId('')
                                      }}
                                      className="rounded-lg bg-indigo-700 px-2.5 py-1.5 text-xs text-white"
                                    >
                                      ذخیره طبقه‌بندی
                                    </button>
                                  ) : (
                                    <>
                                      <button
                                        type="button"
                                        disabled={busyAction || !item.category_type}
                                        onClick={() => void decideAxialClassification(item.category_id, 'accepted')}
                                        className="rounded-lg bg-indigo-700 px-2.5 py-1.5 text-xs text-white disabled:opacity-50"
                                      >
                                        تأیید طبقه‌بندی
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setEditAxialClassification(item.category_type || 'context')
                                          setEditingAxialClassificationId(item.category_id)
                                        }}
                                        className="rounded-lg border border-indigo-200 px-2.5 py-1.5 text-xs text-indigo-800"
                                      >
                                        ویرایش طبقه‌بندی
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => void decideAxialClassification(item.category_id, 'needs_discussion')}
                                        className="rounded-lg border border-amber-300 px-2.5 py-1.5 text-xs text-amber-900"
                                      >
                                        بررسی طبقه‌بندی
                                      </button>
                                      <button
                                        type="button"
                                        onClick={() => void decideAxialClassification(item.category_id, 'rejected')}
                                        className="rounded-lg border border-red-200 px-2.5 py-1.5 text-xs text-red-700"
                                      >
                                        رد طبقه‌بندی
                                      </button>
                                    </>
                                  )
                                ) : null}
                              </div>
                            </div>
                          </details>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <section className="rounded-2xl border border-amber-200 bg-amber-50 p-5">
              <h3 className="font-bold text-amber-950">ورودی‌های تخصیص‌نیافته</h3>
              {axial.unassigned_inputs.length === 0 ? (
                <p className="mt-2 text-sm text-amber-900">
                  همه مفاهیم و کدهای تأییدشده در ساختار پیشنهادی لحاظ شده‌اند.
                </p>
              ) : (
                <div className="mt-3 space-y-3">
                  {axial.unassigned_inputs.map((item) => (
                    <article key={item.id} className="rounded-xl border border-amber-200 bg-white p-4">
                      <p className="text-sm font-semibold">دلیل تخصیص‌نیافتن: {item.reason}</p>
                      <p className="mt-1 break-all text-xs text-slate-500">
                        مفهوم: {item.concept_id} · کدها: {item.source_code_ids.join('، ') || 'ندارد'}
                      </p>
                      <p className="mt-1 text-xs text-slate-500">
                        تصمیم: {decisionLabels[item.researcher_decision] || item.researcher_decision}
                      </p>
                      <div className="mt-2 space-y-1">
                        {item.evidence_links.map((rawEvidence, index) => {
                          const evidence = rawEvidence as Record<string, unknown>
                          return (
                            <blockquote
                              key={`${String(evidence.passage_id)}-${index}`}
                              className="border-r-2 border-amber-300 pr-3 text-xs leading-6 text-slate-600"
                            >
                              {typeof evidence.evidence_quote === 'string'
                                ? evidence.evidence_quote
                                : 'نقل‌قول معتبر موجود نیست'}
                            </blockquote>
                          )
                        })}
                      </div>
                      <div className="mt-2 flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busyAction}
                          onClick={() => void decideAxialUnassigned(item.id, 'accepted')}
                          className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs text-white"
                        >
                          تأیید دلیل
                        </button>
                        <button
                          type="button"
                          onClick={() => void decideAxialUnassigned(item.id, 'needs_discussion')}
                          className="rounded-lg border border-amber-300 px-3 py-1.5 text-xs"
                        >
                          نیازمند بررسی
                        </button>
                        <button
                          type="button"
                          onClick={() => void decideAxialUnassigned(item.id, 'rejected')}
                          className="rounded-lg border border-red-200 px-3 py-1.5 text-xs text-red-700"
                        >
                          رد دلیل
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>
            <button
              type="button"
              onClick={() => void approveVersion()}
              className="rounded-xl bg-emerald-700 px-4 py-3 text-sm font-bold text-white"
            >
              تأیید نسخه مرحله ۲
            </button>
          </>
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

function manualResultCodeStatus(result: Stage1ReviewResult) {
  if (
    result.is_unknown ||
    ['not_reviewed', 'needs_review', 'unsure'].includes(result.model_status)
  ) {
    return 'نیازمند بررسی'
  }
  const originalCode = toParadigmStandard(result.original_paradigm_category)
  const proposedCode = toParadigmStandard(result.proposed_paradigm_category)
  if (originalCode === 'UNKNOWN' || proposedCode === 'UNKNOWN') {
    return 'نیازمند بررسی'
  }
  return originalCode === proposedCode ? 'تأیید' : 'نیازمند اصلاح'
}

async function copyTextToClipboard(text: string) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text)
      return
    } catch {
      // Fall back to the selection-based copy path when clipboard permissions are unavailable.
    }
  }

  if (typeof document.execCommand !== 'function') {
    throw new Error('مرورگر اجازه کپی خودکار را نمی‌دهد.')
  }
  const textArea = document.createElement('textarea')
  textArea.value = text
  textArea.setAttribute('readonly', '')
  textArea.style.position = 'fixed'
  textArea.style.opacity = '0'
  document.body.appendChild(textArea)
  let copied = false
  try {
    textArea.focus()
    textArea.select()
    copied = document.execCommand('copy')
  } finally {
    textArea.remove()
  }
  if (!copied) throw new Error('مرورگر نتوانست متن را کپی کند.')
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
  const [stage2InputPreview, setStage2InputPreview] =
    useState<Stage2InputPreview | null>(null)
  const [stage2SelectedCodeIds, setStage2SelectedCodeIds] = useState<string[]>([])
  const [stage2PreflightOpen, setStage2PreflightOpen] = useState(false)
  const [repositories, setRepositories] = useState<
    Record<string, ParadigmRepositoryItem[]>
  >({})
  const [categories, setCategories] = useState<CategoryDevelopmentItem[]>([])
  const [merges, setMerges] = useState<MergeProposal[]>([])
  const [models, setModels] = useState<TheoreticalModel[]>([])
  const [stage1Mode, setStage1Mode] = useState<'manual' | 'ai'>('manual')
  const [stage1Bundles, setStage1Bundles] =
    useState<Stage1ReviewBundles | null>(null)
  const [copiedPromptId, setCopiedPromptId] = useState('')
  const [reopenedManualBundleId, setReopenedManualBundleId] = useState('')
  const [savedManualBundleIds, setSavedManualBundleIds] = useState<string[]>([])
  const [manualPasteTexts, setManualPasteTexts] =
    useState<Record<string, string>>({})
  const [manualPreviews, setManualPreviews] =
    useState<Record<string, Stage1ManualPreview>>({})
  const [manualResults, setManualResults] =
    useState<Stage1ManualResults | null>(null)
  const [manualEditingId, setManualEditingId] = useState('')
  const [manualEditText, setManualEditText] = useState('')
  const [manualEditCode, setManualEditCode] = useState('')
  const [manualReplacementCounts, setManualReplacementCounts] =
    useState<Record<string, number>>({})
  const [jobId, setJobId] = useState('')
  const [jobStatus, setJobStatus] = useState('')
  const [jobProgress, setJobProgress] = useState<AnalysisJobResponse['progress'] | null>(null)
  const [jobErrors, setJobErrors] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const copyPrompt = async (prompt: string, bundleId: string) => {
    try {
      await copyTextToClipboard(prompt)
      setCopiedPromptId(bundleId)
      setError(null)
    } catch (copyError) {
      setCopiedPromptId('')
      setError(
        copyError instanceof Error
          ? `کپی پرامپت ممکن نبود: ${copyError.message}`
          : 'کپی پرامپت ممکن نبود.',
      )
    }
  }
  const isManualBundleSaved = (bundle: Stage1ReviewBundle) =>
    savedManualBundleIds.includes(bundle.id) ||
    (bundle.concept_numbers.length > 0 &&
      bundle.concept_numbers.every((number) =>
        manualResults?.results.some(
          (result) =>
            result.bundle_id === bundle.id &&
            result.concept_number === number,
        ),
      ))
  const manualReviewLocked = manualResults?.lock?.status === 'locked'
  const reopenedManualBundleIndex =
    stage1Bundles?.bundles.findIndex(
      (bundle) => bundle.id === reopenedManualBundleId,
    ) ?? -1
  const activeManualBundleIndex =
    reopenedManualBundleIndex >= 0
      ? reopenedManualBundleIndex
      : stage1Bundles?.bundles.findIndex((bundle) => !isManualBundleSaved(bundle)) ?? -1
  const activeManualBundle =
    activeManualBundleIndex >= 0
      ? stage1Bundles?.bundles[activeManualBundleIndex]
      : undefined
  const jobStatusLabels: Record<string, string> = {
    queued: 'در صف',
    running: 'در حال اجرا',
    completed: 'تکمیل‌شده',
    failed: 'ناموفق',
    paused: 'متوقف',
    cancelled: 'لغوشده',
  }
  const setJobSnapshot = useCallback((result: AnalysisJobResponse | null) => {
    if (!result) {
      setJobId('')
      setJobStatus('')
      setJobProgress(null)
      setJobErrors([])
      return
    }
    setJobId(result.job.id)
    setJobStatus(result.job.status)
    setJobProgress(result.progress)
    setJobErrors(
      result.batches
        .filter((batch) => batch.status === 'failed' && batch.error_message)
        .map((batch) => {
          const reason = batch.error_message === 'quota'
            ? 'سهمیه یا اعتبار ارائه‌دهنده هوش مصنوعی کافی نیست.'
            : batch.error_message
          return `بسته ${batch.batch_index}: ${reason}`
        }),
    )
  }, [])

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
        if (stage === 1) {
          setStage1Mode(activeVersion.execution_mode === 'ai' ? 'ai' : 'manual')
        }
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
      try {
        setStage1Bundles(
          await stage1Api.createReviewBundles(projectIdValue, versionId),
        )
      } catch (bundleError) {
        setStage1Bundles(null)
        setError(
          bundleError instanceof Error
            ? bundleError.message
            : 'ساخت بسته‌های بازبینی ممکن نبود.',
        )
      }
      try {
        setManualResults(
          await stage1Api.manualResults(projectIdValue, versionId),
        )
      } catch {
        setManualResults(null)
      }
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
    if (stage !== 1 || !selectedVersionId) return
    let current = true
    void jobsApi.active(projectId, selectedVersionId)
      .then((result) => {
        if (current) setJobSnapshot(result)
      })
      .catch((jobError) => {
        if (current) {
          setError(
            jobError instanceof Error
              ? jobError.message
              : 'وضعیت پردازش فعال بارگذاری نشد',
          )
        }
      })
    return () => {
      current = false
    }
  }, [selectedVersionId, stage, projectId, setJobSnapshot])

  useEffect(() => {
    if (!jobId) return
    const timer = window.setInterval(async () => {
      try {
        const result = await jobsApi.get(projectId, jobId)
        setJobSnapshot(result)
        if (['completed', 'failed', 'cancelled'].includes(result.job.status)) {
          window.clearInterval(timer)
          await loadStageContent(projectId, stage, selectedVersionId)
        }
      } catch {
        // Keep the existing job state visible.
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [jobId, projectId, stage, selectedVersionId, setJobSnapshot])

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
        ...(stage === 1 ? { execution_mode: stage1Mode } : {}),
      }
      await stagesApi.createVersion(projectId, stage, payload)
      await loadVersionsForInterview(selectedInterviewId, '')
    } catch (createError) {
      setError(createError instanceof Error ? createError.message : 'ایجاد نسخه ممکن نبود')
    } finally {
      setBusy(false)
    }
  }

  const createAndRunJob = async (approvedCodeIds: string[] = []) => {
    if (stage !== 1 && !selectedVersionId) {
      setError('ابتدا یک نسخه ایجاد کنید.')
      return false
    }
    setBusy(true)
    setError(null)
    let stageVersionId = selectedVersionId
    try {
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
        if (analysisInput.summary.concepts_count === 0) {
          throw new Error('برای این مصاحبه هنوز مفهومی ثبت نشده است.')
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
            execution_mode: 'ai',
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
        ...(stage === 2 ? { approved_code_ids: approvedCodeIds } : {}),
      })
      setJobStatus('queued')
      setJobProgress(null)
      setJobErrors([])
      setJobId(String(created.job_id))
      await jobsApi.run(projectId, String(created.job_id))
      return true
    } catch (jobError) {
      if (stageVersionId) {
        try {
          const activeJob = await jobsApi.active(projectId, stageVersionId)
          if (activeJob) {
            setJobSnapshot(activeJob)
            return false
          }
        } catch {
          // Keep the original creation error visible if the status lookup fails.
        }
      }
      setError(jobError instanceof Error ? jobError.message : 'شروع پردازش ممکن نبود')
      return false
    } finally {
      setBusy(false)
    }
  }

  const startJob = async () => {
    if (stage !== 2) {
      await createAndRunJob()
      return
    }
    if (!selectedVersionId || !selectedInterviewId) {
      setError('ابتدا مصاحبه و نسخه مرحله ۲ را انتخاب کنید.')
      return
    }

    setBusy(true)
    setError(null)
    try {
      const preview = await stage2Api.inputPreview(
        projectId,
        selectedVersionId,
        selectedInterviewId,
      )
      setStage2InputPreview(preview)
      setStage2SelectedCodeIds(preview.codes.map((code) => code.id))
      setStage2PreflightOpen(true)
    } catch (previewError) {
      setError(
        previewError instanceof Error
          ? previewError.message
          : 'بارگذاری ورودی‌های تأییدشده مرحله ۲ ممکن نبود',
      )
    } finally {
      setBusy(false)
    }
  }

  const confirmStage2Run = async () => {
    const started = await createAndRunJob(stage2SelectedCodeIds)
    if (started) setStage2PreflightOpen(false)
  }

  const decideReview = async (
    reviewId: string,
    payload: Record<string, unknown>,
  ) => {
    setError(null)
    try {
      await stage1Api.decideReview(projectId, reviewId, payload)
      await loadStageContent(projectId, stage, selectedVersionId)
    } catch (decisionError) {
      setError(
        decisionError instanceof Error
          ? decisionError.message
          : 'ذخیره تصمیم پژوهشگر ممکن نبود',
      )
      throw decisionError
    }
  }

  const decideAxialProposal = async (
    decision: string,
    approvedValue?: string,
  ) => {
    if (!axial) return
    setError(null)
    try {
      await stage2Api.decideProposal(projectId, axial.id, {
        decision,
        approved_central_phenomenon: approvedValue,
        researcher: 'researcher',
      })
      await loadStageContent(projectId, stage, selectedVersionId)
    } catch (decisionError) {
      setError(
        decisionError instanceof Error
          ? decisionError.message
          : 'ذخیره تصمیم پدیده محوری ممکن نبود',
      )
    }
  }

  const decideAxialText = async (
    itemId: string,
    decision: string,
    approvedText?: string,
  ) => {
    setError(null)
    try {
      await stage2Api.decideCategory(projectId, itemId, {
        decision,
        approved_text: approvedText,
        researcher: 'researcher',
      })
      await loadStageContent(projectId, stage, selectedVersionId)
    } catch (decisionError) {
      setError(
        decisionError instanceof Error
          ? decisionError.message
          : 'ذخیره تصمیم متن مقوله ممکن نبود',
      )
    }
  }

  const decideAxialClassification = async (
    itemId: string,
    decision: string,
    approvedCategoryType?: string,
  ) => {
    setError(null)
    try {
      await stage2Api.decideClassification(projectId, itemId, {
        decision,
        approved_category_type: approvedCategoryType,
        researcher: 'researcher',
      })
      await loadStageContent(projectId, stage, selectedVersionId)
    } catch (decisionError) {
      setError(
        decisionError instanceof Error
          ? decisionError.message
          : 'ذخیره تصمیم طبقه‌بندی ممکن نبود',
      )
    }
  }

  const decideAxialUnassigned = async (
    unassignedId: string,
    decision: string,
  ) => {
    setError(null)
    try {
      await stage2Api.decideUnassigned(projectId, unassignedId, {
        decision,
        researcher: 'researcher',
      })
      await loadStageContent(projectId, stage, selectedVersionId)
    } catch (decisionError) {
      setError(
        decisionError instanceof Error
          ? decisionError.message
          : 'ذخیره تصمیم ورودی تخصیص‌نیافته ممکن نبود',
      )
    }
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
            {stage === 1 ? (
              <>
                <button
                  type="button"
                  onClick={() => void (async () => {
                    if (!selectedInterviewId) {
                      setError('ابتدا یک مصاحبه را انتخاب کنید.')
                      return
                    }
                    setBusy(true)
                    setError(null)
                    try {
                      const scopeKey = `interview:${selectedInterviewId}`
                      let scopedVersions = await stagesApi.versions(
                        projectId,
                        1,
                        scopeKey,
                      )
                      let manualVersion = scopedVersions.find(
                        (version) =>
                          version.execution_mode === 'manual' &&
                          (version.status === 'draft' || version.status === 'under_review'),
                      )
                      if (!manualVersion) {
                        manualVersion = await stagesApi.createVersion(
                          projectId,
                          1,
                          {
                            scope_key: scopeKey,
                            input_version_ids: [],
                            output_data: {},
                            created_by: 'researcher',
                            execution_mode: 'manual',
                          },
                        )
                        scopedVersions = [manualVersion, ...scopedVersions]
                      }
                      setVersions(scopedVersions)
                      setSelectedVersionId(manualVersion.id)
                      setStage1Mode('manual')
                      setSavedManualBundleIds([])
                      const bundles = await stage1Api.createReviewBundles(
                        projectId,
                        manualVersion.id,
                      )
                      setStage1Bundles(bundles)
                      await loadStageContent(projectId, 1, manualVersion.id)
                    } catch (manualError) {
                      setError(
                        manualError instanceof Error
                          ? manualError.message
                          : 'آماده‌سازی بازبینی دستی ممکن نبود.',
                      )
                    } finally {
                      setBusy(false)
                    }
                  })()}
                  disabled={busy}
                  className={`rounded-xl border px-4 py-2.5 text-sm font-semibold ${
                    stage1Mode === 'manual'
                      ? 'border-brand-700 bg-brand-50 text-brand-800'
                      : 'border-slate-300 bg-white text-slate-700'
                  }`}
                >
                  اجرای مرحله به صورت دستی
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setStage1Mode('ai')
                    void (async () => {
                      setBusy(true)
                      setError(null)
                      try {
                        const started = await createAndRunJob()
                        if (!started) return
                        const scopedVersions = await stagesApi.versions(
                          projectId,
                          1,
                          `interview:${selectedInterviewId}`,
                        )
                        const aiVersion =
                          scopedVersions.find(
                            (version) =>
                              version.status === 'draft' ||
                              version.status === 'under_review',
                          ) || scopedVersions[0]
                        if (!aiVersion) return
                        setStage1Bundles(
                          await stage1Api.createReviewBundles(
                            projectId,
                            aiVersion.id,
                          ),
                        )
                      } catch (bundleError) {
                        setError(
                          bundleError instanceof Error
                            ? bundleError.message
                            : 'آماده‌سازی بسته‌های بازبینی ممکن نبود',
                        )
                      } finally {
                        setBusy(false)
                      }
                    })()
                  }}
                  disabled={
                    busy ||
                    ['queued', 'running', 'paused'].includes(jobStatus) ||
                    !selectedInterviewId
                  }
                  className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
                >
                  {busy ? <LoaderCircle size={17} className="animate-spin" /> : <Play size={17} />}
                  اجرا با API هوش مصنوعی
                </button>
              </>
            ) : (
              <>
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
                ['queued', 'running', 'paused'].includes(jobStatus) ||
                (stage === 1 ? !selectedInterviewId : !selectedVersionId)
              }
              className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
            >
              {busy ? <LoaderCircle size={17} className="animate-spin" /> : <Play size={17} />}
              {['queued', 'running', 'paused'].includes(jobStatus)
                ? 'پردازش موجود'
                : 'شروع تحلیل'}
            </button>
              </>
            )}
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
                setSavedManualBundleIds([])
                setManualResults(null)
                setStage2InputPreview(null)
                setStage2PreflightOpen(false)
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
              onChange={(event) => {
                setSelectedVersionId(event.target.value)
                if (stage === 1) {
                  setSavedManualBundleIds([])
                  setReopenedManualBundleId('')
                  setManualResults(null)
                  const selected = versions.find(
                    (version) => version.id === event.target.value,
                  )
                  setStage1Mode(
                    selected?.execution_mode === 'ai' ? 'ai' : 'manual',
                  )
                  setStage1Bundles(null)
                }
                setStage2InputPreview(null)
                setStage2PreflightOpen(false)
              }}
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

        {stage2PreflightOpen && stage2InputPreview ? (
          <section
            role="dialog"
            aria-modal="true"
            aria-labelledby="stage2-preflight-title"
            className="mt-5 rounded-2xl border border-brand-200 bg-white p-5 shadow-sm"
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 id="stage2-preflight-title" className="text-lg font-bold">
                  تأیید ورودی‌های تحلیل مرحله ۲
                </h2>
                <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-600">
                  متن کامل مصاحبه و همه مفاهیم واجد شرایطِ تأییدشده در مرحله ۱ وارد تحلیل می‌شوند.
                  کدهای پیوندخورده فقط پس از تأیید شما استفاده خواهند شد.
                </p>
              </div>
              <button
                type="button"
                disabled={!stage2InputPreview.codes.length}
                onClick={() => setStage2SelectedCodeIds(
                  stage2SelectedCodeIds.length === stage2InputPreview.codes.length
                    ? []
                    : stage2InputPreview.codes.map((code) => code.id),
                )}
                className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:cursor-not-allowed disabled:opacity-50"
              >
                {!stage2InputPreview.codes.length
                  ? 'کدی برای انتخاب نیست'
                  : stage2SelectedCodeIds.length === stage2InputPreview.codes.length
                  ? 'لغو انتخاب همه کدها'
                  : 'انتخاب همه کدها'}
              </button>
            </div>
            <div className="mt-4 grid gap-2 rounded-xl bg-slate-50 p-4 text-sm sm:grid-cols-3">
              <p>مفاهیم تأییدشده: <b>{stage2InputPreview.concept_count}</b></p>
              <p>کدهای انتخاب‌شده: <b>{stage2SelectedCodeIds.length}</b> از {stage2InputPreview.code_count}</p>
              <p>بخش‌های متن مصاحبه: <b>{stage2InputPreview.passage_count}</b></p>
            </div>
            <div className="mt-4 max-h-72 overflow-y-auto rounded-xl border border-slate-200">
              {stage2InputPreview.codes.length ? (
                stage2InputPreview.codes.map((code) => (
                  <label
                    key={code.id}
                    className="flex cursor-pointer items-start gap-3 border-b border-slate-100 p-3 last:border-b-0"
                  >
                    <input
                      type="checkbox"
                      checked={stage2SelectedCodeIds.includes(code.id)}
                      onChange={(event) => {
                        setStage2SelectedCodeIds((selected) => (
                          event.target.checked
                            ? [...selected, code.id]
                            : selected.filter((id) => id !== code.id)
                        ))
                      }}
                      className="mt-1"
                    />
                    <span className="min-w-0">
                      <span className="block font-semibold">{code.code_text}</span>
                      {code.description ? (
                        <span className="mt-1 block text-xs text-slate-600">
                          {code.description}
                        </span>
                      ) : null}
                      <span className="mt-1 block break-all text-xs text-slate-400" dir="ltr">
                        {code.id} · مفاهیم منبع: {code.concept_source_keys.join('، ')}
                      </span>
                    </span>
                  </label>
                ))
              ) : (
                <p className="p-4 text-sm text-slate-500">
                  برای این مفاهیم کد پیوندخورده‌ای وجود ندارد؛ تحلیل با مفاهیم تأییدشده انجام می‌شود.
                </p>
              )}
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={() => void confirmStage2Run()}
                className="rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
              >
                {busy ? 'در حال ثبت...' : 'تأیید کدها و آغاز تحلیل'}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => setStage2PreflightOpen(false)}
                className="rounded-xl border border-slate-300 px-4 py-2.5 text-sm font-semibold"
              >
                انصراف
              </button>
            </div>
          </section>
        ) : null}

        {jobId ? (
          <div className="mt-5 rounded-xl border border-slate-200 bg-white p-3">
            <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-slate-600">
              شناسه پردازش: <b dir="ltr">{jobId}</b> · وضعیت: <b>{jobStatusLabels[jobStatus] || 'در صف'}</b>
            </span>
            {jobProgress ? (
              <span className="text-sm text-slate-600">
                پیشرفت {jobProgress.completed}/{jobProgress.total} · ناموفق: {jobProgress.failed}
              </span>
            ) : null}
            <button
              type="button"
              onClick={() => void jobsApi.pause(projectId, jobId).catch((pauseError) => setError(pauseError instanceof Error ? pauseError.message : 'توقف پردازش ممکن نبود'))}
              className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 text-sm"
            >
              <Pause size={15} /> توقف
            </button>
            <button
              type="button"
              onClick={() => void jobsApi.resume(projectId, jobId).then(() => setJobStatus('running')).catch((resumeError) => setError(resumeError instanceof Error ? resumeError.message : 'ادامه پردازش ممکن نبود'))}
              className="inline-flex items-center gap-1 rounded-lg border px-3 py-2 text-sm"
            >
              <Play size={15} /> ادامه
            </button>
            <button
              type="button"
              onClick={() => void jobsApi.cancel(projectId, jobId).then(() => setJobStatus('cancelled')).catch((cancelError) => setError(cancelError instanceof Error ? cancelError.message : 'لغو پردازش ممکن نبود'))}
              className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-3 py-2 text-sm text-red-700"
            >
              <Square size={15} /> لغو
            </button>
            </div>
            {jobErrors.length ? (
              <ul className="mt-3 list-inside list-disc text-sm text-red-700">
                {jobErrors.map((message) => <li key={message}>{message}</li>)}
              </ul>
            ) : null}
          </div>
        ) : null}

        {stage === 1 && stage1Mode === 'manual' ? (
          <section className="mt-5 space-y-4">
            <div className="rounded-2xl border border-brand-200 bg-white p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-bold text-slate-950">
                    پرامپت بازبینی هوش مصنوعی
                  </h2>
                  {activeManualBundle ? (
                    <p className="mt-1 text-sm text-slate-600">
                      بسته {activeManualBundleIndex + 1} از {stage1Bundles?.bundles.length}
                      {' · '}مفاهیم:{' '}
                      {activeManualBundle.concept_numbers.join('، ') || 'ندارد'}
                      {' · '}نسخه پرامپت {stage1Bundles?.prompt_version}
                    </p>
                  ) : (
                    <p className="mt-2 text-sm text-emerald-700">
                      {stage1Bundles?.bundles.length
                        ? 'خروجی همه بسته‌ها ذخیره شده است.'
                        : 'بسته‌ای ساخته نشد؛ علت ممکن است نبود مفهومی مرتبط در دیتابیس باشد.'}
                    </p>
                  )}
                </div>
                {activeManualBundle ? (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        void copyPrompt(activeManualBundle.complete_prompt, activeManualBundle.id)
                      }}
                      className="rounded-lg border border-brand-300 bg-brand-50 px-3 py-2 text-sm font-bold text-brand-800"
                    >
                      {copiedPromptId === activeManualBundle.id
                        ? 'کپی شد'
                        : 'کپی پرامپت کامل'}
                    </button>
                    {activeManualBundle.id === reopenedManualBundleId ? (
                      <button
                        type="button"
                        onClick={() => setReopenedManualBundleId('')}
                        className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                      >
                        بستن بسته
                      </button>
                    ) : null}
                  </div>
                ) : null}
              </div>
              {activeManualBundle ? (
                <pre
                  dir="auto"
                  className="mt-4 max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-6"
                >
                  {activeManualBundle.complete_prompt}
                </pre>
              ) : null}
              {stage1Bundles?.bundles.some(isManualBundleSaved) ? (
                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3">
                  <span className="text-sm text-slate-600">
                    برای اصلاح خروجی ثبت‌شده، بسته را دوباره باز کنید:
                  </span>
                  {stage1Bundles.bundles
                    .filter(isManualBundleSaved)
                    .map((bundle) => (
                      <button
                        key={bundle.id}
                        type="button"
                        disabled={manualReviewLocked}
                        onClick={() => {
                          setReopenedManualBundleId(bundle.id)
                          setManualPasteTexts((values) => ({
                            ...values,
                            [bundle.id]: '',
                          }))
                          setManualPreviews((previews) => {
                            const next = { ...previews }
                            delete next[bundle.id]
                            return next
                          })
                        }}
                        className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm font-bold text-amber-900 disabled:opacity-50"
                      >
                        بازگشایی بسته {bundle.bundle_index} برای اصلاح
                      </button>
                    ))}
                </div>
              ) : null}
            </div>
            <section className="rounded-2xl border border-slate-200 bg-white p-5">
              <h2 className="text-lg font-bold text-slate-950">
                دریافت خروجی متن‌محور هوش مصنوعی
              </h2>
              <p className="mt-1 text-sm leading-6 text-slate-600">
                خروجی بستهٔ جاری را پردازش و ثبت کنید؛ پس از ثبت، بسته بسته می‌شود. برای اصلاح خروجی ذخیره‌شده، همان بسته را از بخش بالا باز کنید.
              </p>
              {activeManualBundle ? (() => {
                const bundle = activeManualBundle
                const bundleNumber = activeManualBundleIndex + 1
                const pasteText = manualPasteTexts[bundle.id] || ''
                const preview = manualPreviews[bundle.id]
                const replacementCount = manualReplacementCounts[bundle.id] || 0
                const report = preview?.validation_report as {
                  missing_numbers?: number[]
                  fabricated_numbers?: number[]
                  invalid_values?: Array<{ number: number; reason: string }>
                  probable_incomplete?: boolean
                } | undefined

                const markBundleSaved = () => {
                  setSavedManualBundleIds((ids) =>
                    ids.includes(bundle.id) ? ids : [...ids, bundle.id],
                  )
                  setManualPreviews((previews) => {
                    const next = { ...previews }
                    delete next[bundle.id]
                    return next
                  })
                  setManualPasteTexts((values) => {
                    const next = { ...values }
                    delete next[bundle.id]
                    return next
                  })
                  setReopenedManualBundleId((current) =>
                    current === bundle.id ? '' : current,
                  )
                }

                return (
                  <article
                    key={bundle.id}
                    className="mt-4 rounded-xl border border-slate-200 p-4"
                  >
                    <h3 className="font-bold text-slate-950">
                      خروجی پرامپت {bundleNumber}
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">
                      مفاهیم: {bundle.concept_numbers.join('، ') || 'ندارد'}
                    </p>
                    <textarea
                      aria-label={`خروجی پرامپت ${bundleNumber}`}
                      value={pasteText}
                      onChange={(event) => {
                        setManualPasteTexts((values) => ({
                          ...values,
                          [bundle.id]: event.target.value,
                        }))
                        setManualPreviews((previews) => {
                          const next = { ...previews }
                          delete next[bundle.id]
                          return next
                        })
                        setManualReplacementCounts((counts) => ({
                          ...counts,
                          [bundle.id]: 0,
                        }))
                      }}
                      rows={10}
                      className="mt-3 w-full rounded-xl border border-slate-300 p-3 font-mono text-sm"
                      placeholder="خروجی این بسته را اینجا وارد کنید..."
                    />
                    <button
                      type="button"
                      disabled={
                        !selectedVersionId ||
                        !selectedInterviewId ||
                        !pasteText.trim() ||
                        busy
                      }
                      onClick={() => void (async () => {
                        setBusy(true)
                        setError(null)
                        try {
                          const nextPreview = await stage1Api.saveManualPaste(
                            projectId,
                            selectedVersionId,
                            {
                              interview_id: selectedInterviewId,
                              raw_text: pasteText,
                              attempt_no: 1,
                              bundle_id: bundle.id,
                              bundle_index: bundle.bundle_index,
                              prompt_version: stage1Bundles?.prompt_version,
                            },
                          )
                          setManualPreviews((previews) => ({
                            ...previews,
                            [bundle.id]: nextPreview,
                          }))
                          setManualReplacementCounts((counts) => ({
                            ...counts,
                            [bundle.id]: 0,
                          }))
                        } catch (pasteError) {
                          setError(pasteError instanceof Error ? pasteError.message : 'پاسخ مدل پردازش نشد.')
                        } finally {
                          setBusy(false)
                        }
                      })()}
                      className="mt-3 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
                    >
                      پردازش خروجی پرامپت {bundleNumber}
                    </button>

                    {preview ? (
                      <div className="mt-4 rounded-xl border border-violet-200 bg-violet-50/30 p-4">
                        <p className="text-xs text-slate-600">
                          وضعیت: {preview.status === 'parsed'
                            ? 'آماده ثبت'
                            : preview.status === 'needs_review'
                              ? 'نیازمند بازبینی'
                              : preview.status}
                          {' · '}ترمیم‌ها: {preview.repair_log.length}
                        </p>
                        <div className="mt-3 space-y-1 text-xs text-slate-700">
                          <p>مفاهیم جاافتاده: {report?.missing_numbers?.join('، ') || 'ندارد'}</p>
                          <p>مفاهیم نامعتبر: {report?.fabricated_numbers?.join('، ') || 'ندارد'}</p>
                          <p>مقادیر نامعتبر: {report?.invalid_values?.map((item) => `${item.number}: ${item.reason}`).join(' | ') || 'ندارد'}</p>
                          {report?.probable_incomplete ? (
                            <p className="font-bold text-amber-800">احتمال ناقص بودن خروجی وجود دارد.</p>
                          ) : null}
                        </div>
                        {preview.duplicate ? (
                          <p className="mt-3 text-sm font-bold text-amber-800">
                            این خروجی تکراری است و رکورد جدیدی ایجاد نمی‌کند.
                          </p>
                        ) : null}
                        <div className="mt-4 flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void (async () => {
                              setBusy(true)
                              setError(null)
                              try {
                                const confirmation = await stage1Api.confirmManualPaste(
                                  projectId,
                                  selectedVersionId,
                                  preview.paste_id,
                                  false,
                                )
                                const skippedCount = Array.isArray(
                                  confirmation.skipped_existing_result_ids,
                                )
                                  ? confirmation.skipped_existing_result_ids.length
                                  : 0
                                setManualReplacementCounts((counts) => ({
                                  ...counts,
                                  [bundle.id]: skippedCount,
                                }))
                                if (!skippedCount) markBundleSaved()
                                setManualResults(
                                  await stage1Api.manualResults(projectId, selectedVersionId),
                                )
                              } catch (confirmError) {
                                setError(confirmError instanceof Error ? confirmError.message : 'ثبت نتایج ممکن نبود.')
                              } finally {
                                setBusy(false)
                              }
                            })()}
                            className="rounded-lg bg-emerald-700 px-3 py-2 text-sm font-bold text-white disabled:opacity-50"
                          >
                            تأیید و ثبت نتایج
                          </button>
                          {replacementCount > 0 ? (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => void (async () => {
                                setBusy(true)
                                setError(null)
                                try {
                                  await stage1Api.confirmManualPaste(
                                    projectId,
                                    selectedVersionId,
                                    preview.paste_id,
                                    true,
                                  )
                                  markBundleSaved()
                                  setManualReplacementCounts((counts) => ({
                                    ...counts,
                                    [bundle.id]: 0,
                                  }))
                                  setManualResults(
                                    await stage1Api.manualResults(projectId, selectedVersionId),
                                  )
                                } catch (replaceError) {
                                  setError(replaceError instanceof Error ? replaceError.message : 'جایگزینی نتایج ممکن نبود.')
                                } finally {
                                  setBusy(false)
                                }
                              })()}
                              className="rounded-lg border border-amber-400 bg-amber-50 px-3 py-2 text-sm font-bold text-amber-900"
                            >
                              جایگزین کن ({replacementCount})
                            </button>
                          ) : null}
                          <button
                            type="button"
                            onClick={() => {
                              setManualPreviews((previews) => {
                                const next = { ...previews }
                                delete next[bundle.id]
                                return next
                              })
                              setManualReplacementCounts((counts) => ({
                                ...counts,
                                [bundle.id]: 0,
                              }))
                            }}
                            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                          >
                            انصراف
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </article>
                )
              })() : stage1Bundles?.bundles.length ? (
                <p className="mt-4 rounded-xl bg-emerald-50 p-4 text-sm text-emerald-800">
                  خروجی همهٔ بسته‌ها ذخیره شده است؛ خروجی‌های ثبت‌شده بسته شده‌اند.
                </p>
              ) : null}
            </section>

            {manualResults?.results.length ? (
              <section className="rounded-2xl border border-slate-200 bg-white p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="text-lg font-bold">جدول بازبینی پژوهشگر</h2>
                  <button
                    type="button"
                    disabled={!manualResults.can_finalize || busy}
                    onClick={() => void (async () => {
                      setBusy(true)
                      setError(null)
                      try {
                        await stage1Api.lockInterview(projectId, selectedVersionId)
                        setManualResults(
                          await stage1Api.manualResults(projectId, selectedVersionId),
                        )
                      } catch (lockError) {
                        setError(lockError instanceof Error ? lockError.message : 'قفل نهایی ممکن نبود.')
                      } finally {
                        setBusy(false)
                      }
                    })()}
                    className="rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
                  >
                    تأیید نهایی مصاحبه
                  </button>
                  {manualResults.lock?.status === 'locked' ? (
                    <button
                      type="button"
                      onClick={() => {
                        const reason = window.prompt('دلیل باز کردن قفل مصاحبه را وارد کنید:')
                        if (!reason?.trim()) return
                        void stage1Api.unlockInterview(
                          projectId,
                          selectedVersionId,
                          reason,
                        ).then(() => stage1Api.manualResults(projectId, selectedVersionId))
                          .then(setManualResults)
                          .catch((unlockError) => setError(
                            unlockError instanceof Error ? unlockError.message : 'باز کردن قفل ممکن نبود.',
                          ))
                      }}
                      className="rounded-xl border border-red-300 px-4 py-2.5 text-sm font-bold text-red-700"
                    >
                      باز کردن قفل
                    </button>
                  ) : null}
                </div>
                <div className="mt-4 space-y-3">
                  {manualResults.results.map((result) => (
                    <article key={result.id} className="rounded-xl border border-slate-200 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-bold">مفهوم {result.concept_number ?? 'نامشخص'}</p>
                        <span className="rounded-full bg-slate-100 px-3 py-1 text-xs">
                          {MANUAL_REVIEW_STATUS_LABELS[result.model_status]}
                        </span>
                      </div>
                      <div className="mt-3 grid gap-3 text-sm md:grid-cols-2">
                        <p><b>مفهوم اولیه:</b> {result.original_concept_text}</p>
                        <p>
                          <b>کد ثبت‌شده پژوهشگر:</b>{' '}
                          {result.original_paradigm_category
                            ? toParadigmPersian(result.original_paradigm_category)
                            : 'ثبت نشده'}
                        </p>
                        <p><b>مفهوم پیشنهادی:</b> {result.proposed_concept_text || 'ندارد'}</p>
                        <p>
                          <b>کد تأییدشده یا پیشنهادی مدل:</b>{' '}
                          {result.is_unknown
                            ? 'نامشخص؛ نیازمند بررسی پژوهشگر'
                            : result.proposed_paradigm_category
                              ? toParadigmPersian(result.proposed_paradigm_category)
                              : 'در انتظار ارزیابی هوش مصنوعی'}
                        </p>
                        <p><b>وضعیت کد:</b> {manualResultCodeStatus(result)}</p>
                        <p className="md:col-span-2">
                          <b>دلیل تصمیم با استناد به متن مصاحبه:</b>{' '}
                          {result.proposal_reason || 'دلیل پیشنهاد در دسترس نیست.'}
                        </p>
                      </div>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={
                            result.model_status === 'not_reviewed' ||
                            result.model_status === 'needs_review' ||
                            result.model_status === 'unsure' ||
                            result.is_unknown ||
                            manualReviewLocked
                          }
                          onClick={() => void stage1Api.decideManualResult(
                            projectId,
                            result.id,
                            { decision: 'accepted_ai', researcher: 'researcher', if_version: result.if_version },
                          ).then(() => stage1Api.manualResults(projectId, selectedVersionId))
                            .then(setManualResults)
                            .catch((decisionError) => setError(
                              decisionError instanceof Error ? decisionError.message : 'ذخیره تصمیم ممکن نبود.',
                            ))}
                          className="rounded-lg bg-emerald-700 px-3 py-2 text-sm font-bold text-white disabled:opacity-40"
                        >
                          پذیرش پیشنهاد
                        </button>
                        <button
                          type="button"
                          disabled={manualReviewLocked}
                          onClick={() => void stage1Api.decideManualResult(
                            projectId,
                            result.id,
                            { decision: 'kept_original', researcher: 'researcher', if_version: result.if_version },
                          ).then(() => stage1Api.manualResults(projectId, selectedVersionId))
                            .then(setManualResults)
                            .catch((decisionError) => setError(
                              decisionError instanceof Error ? decisionError.message : 'ذخیره تصمیم ممکن نبود.',
                            ))}
                          className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                        >
                          حفظ مقدار اولیه
                        </button>
                        <button
                          type="button"
                          disabled={manualReviewLocked}
                          onClick={() => {
                            setManualEditingId(result.id)
                            setManualEditText(result.original_concept_text)
                            setManualEditCode('')
                          }}
                          className="rounded-lg border border-brand-300 px-3 py-2 text-sm text-brand-800"
                        >
                          ویرایش دستی
                        </button>
                      </div>
                      {manualEditingId === result.id ? (
                        <div className="mt-3 grid gap-3 rounded-xl border border-brand-200 bg-brand-50/40 p-3 md:grid-cols-2">
                          <label className="text-sm font-bold">
                            کد نهایی
                            <select
                              aria-label="کد نهایی"
                              value={manualEditCode}
                              onChange={(event) => setManualEditCode(event.target.value)}
                              className="mt-2 w-full rounded-lg border border-slate-300 bg-white p-2"
                            >
                              <option value="" disabled>یکی از شش جایگاه را انتخاب کنید</option>
                              <option value="CAUSAL">شرایط علّی</option>
                              <option value="CONTEXT">شرایط زمینه‌ای</option>
                              <option value="INTERVENING">شرایط مداخله‌گر</option>
                              <option value="STRATEGY">راهبردهای کنش و تعامل</option>
                              <option value="CONSEQUENCE">پیامدها</option>
                              <option value="CENTRAL">پدیده محوری</option>
                            </select>
                          </label>
                          <label className="text-sm font-bold">
                            مفهوم نهایی
                            <textarea
                              aria-label="مفهوم نهایی"
                              value={manualEditText}
                              onChange={(event) => setManualEditText(event.target.value)}
                              rows={3}
                              className="mt-2 w-full rounded-lg border border-slate-300 p-2"
                            />
                          </label>
                          <button
                            type="button"
                            disabled={!manualEditText.trim() || !manualEditCode}
                            onClick={() => void stage1Api.decideManualResult(
                              projectId,
                              result.id,
                              {
                                decision: 'modified',
                                final_concept_text: manualEditText,
                                final_paradigm_category: manualEditCode,
                                researcher: 'researcher',
                                if_version: result.if_version,
                              },
                            ).then(() => stage1Api.manualResults(projectId, selectedVersionId))
                              .then((data) => {
                                setManualResults(data)
                                setManualEditingId('')
                              })
                              .catch((decisionError) => setError(
                                decisionError instanceof Error ? decisionError.message : 'ذخیره ویرایش ممکن نبود.',
                              ))}
                            className="rounded-lg bg-brand-700 px-3 py-2 text-sm font-bold text-white disabled:opacity-50"
                          >
                            ثبت ویرایش
                          </button>
                        </div>
                      ) : null}
                    </article>
                  ))}
                </div>
              </section>
            ) : null}
          </section>
        ) : null}

        {stage === 1 && stage1Mode === 'ai' ? (
          <section className="mt-5 rounded-2xl border border-violet-200 bg-violet-50/40 p-5">
            <h2 className="text-lg font-bold text-slate-950">
              بسته‌های بازبینی هوش مصنوعی
            </h2>
            {!stage1Bundles ? (
              <p className="mt-2 text-sm text-slate-600">
                برای آماده‌سازی بسته‌ها، «اجرای مرحله با API هوش مصنوعی» را بزنید.
              </p>
            ) : (
              <div className="mt-4 space-y-3">
                {stage1Bundles.bundles.map((bundle) => (
                  <article
                    key={bundle.id}
                    className="rounded-xl border border-violet-200 bg-white p-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <p className="font-bold text-slate-900">
                          بسته {bundle.bundle_index}
                        </p>
                        <p className="mt-1 text-xs text-slate-500">
                          پرامپت {bundle.prompt_version} · مفاهیم{' '}
                          {bundle.concept_numbers.join('، ') || 'ندارد'} ·
                          حدود {bundle.estimated_tokens} توکن
                        </p>
                        {bundle.oversized ? (
                          <p className="mt-2 text-xs font-bold text-amber-700">
                            یک پاراگراف جداگانه بزرگ‌تر از بودجه معمول نگهداری شد.
                          </p>
                        ) : null}
                      </div>
                      <button
                        type="button"
                        onClick={() => void copyPrompt(bundle.complete_prompt, bundle.id)}
                        className="rounded-lg border border-brand-300 bg-brand-50 px-3 py-2 text-sm font-bold text-brand-800"
                      >
                        {copiedPromptId === bundle.id
                          ? 'کپی شد'
                          : 'کپی پرامپت کامل'}
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        ) : null}

        {loading ? (
          <div className="mt-8 flex items-center gap-2 text-slate-500">
            <LoaderCircle size={18} className="animate-spin" />
            در حال بارگذاری...
          </div>
        ) : (
          stage === 1 && stage1Mode === 'manual' ? null : (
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
              decideAxialProposal={decideAxialProposal}
              decideAxialText={decideAxialText}
              decideAxialClassification={decideAxialClassification}
              decideAxialUnassigned={decideAxialUnassigned}
              approveVersion={approveVersion}
            />
          )
        )}
      </div>
    </main>
  )
}
