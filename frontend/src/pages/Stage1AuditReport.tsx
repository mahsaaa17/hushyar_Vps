import { useState } from 'react'
import { CheckCircle2 } from 'lucide-react'
import type { ConceptReview } from '../types/project'
import {
  PARADIGM_POSITIONS,
  toParadigmPersian,
  toParadigmStandard,
} from '../constants/paradigm'

const PAGE_SIZE = 20

const CATEGORY_LABELS = PARADIGM_POSITIONS

type Props = {
  reviews: ConceptReview[]
  selectedVersionId: string
  decideReview: (
    reviewId: string,
    payload: Record<string, unknown>,
  ) => Promise<void>
  approveVersion: () => Promise<void>
}

function currentCode(review: ConceptReview) {
  if (review.original_codes.length) {
    return review.original_codes
      .map((code) => toParadigmPersian(code.code_text))
      .join('، ')
  }
  return review.original_paradigm_categories
    .map((item) => toParadigmPersian(item.category))
    .join('، ') || 'ثبت نشده'
}

function proposedCode(review: ConceptReview) {
  if (review.ai_paradigm_status === 'needs_revision') {
    return review.ai_paradigm_suggestion
      ? toParadigmPersian(review.ai_paradigm_suggestion)
      : 'نامشخص؛ نیازمند بررسی پژوهشگر'
  }
  if (review.ai_paradigm_status === 'researcher_review_required') {
    return 'نامشخص؛ نیازمند بررسی پژوهشگر'
  }
  if (review.ai_paradigm_status === 'approved_unchanged') {
    return 'بدون تغییر؛ حفظ کد فعلی'
  }
  return 'در انتظار ارزیابی هوش مصنوعی'
}

function proposedConcept(review: ConceptReview) {
  if (review.ai_formulation_status === 'needs_revision') {
    return review.ai_formulation_suggestion ||
      'نامشخص؛ نیازمند بررسی پژوهشگر'
  }
  if (review.ai_formulation_status === 'researcher_review_required') {
    return 'نامشخص؛ نیازمند بررسی پژوهشگر'
  }
  if (review.ai_formulation_status === 'approved_unchanged') {
    return 'بدون تغییر؛ حفظ مفهوم فعلی'
  }
  return 'در انتظار ارزیابی هوش مصنوعی'
}

function verifiedQuote(review: ConceptReview) {
  if (!review.evidence_quote || !review.evidence_passage_id) return null
  const passage = review.evidence.find(
    (item) => item.passage_id === review.evidence_passage_id,
  )
  return passage?.passage_text.includes(review.evidence_quote)
    ? review.evidence_quote
    : null
}

function statusForProposal(
  status: ConceptReview['ai_formulation_status'] |
    ConceptReview['ai_paradigm_status'],
) {
  if (status === 'approved_unchanged') return 'حفظ مقدار فعلی'
  if (status === 'needs_revision') return 'پیشنهاد اصلاح'
  if (status === 'researcher_review_required') return 'نیازمند بررسی پژوهشگر'
  return 'در انتظار ارزیابی'
}

export default function Stage1AuditReport({
  reviews,
  selectedVersionId,
  decideReview,
  approveVersion,
}: Props) {
  const [page, setPage] = useState(0)
  const [editingId, setEditingId] = useState('')
  const [finalCode, setFinalCode] = useState('')
  const [finalConcept, setFinalConcept] = useState('')
  const [busyReviewId, setBusyReviewId] = useState('')

  const pageCount = Math.max(1, Math.ceil(reviews.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount - 1)
  const visibleReviews = reviews.slice(
    currentPage * PAGE_SIZE,
    (currentPage + 1) * PAGE_SIZE,
  )

  const confirm = async (review: ConceptReview) => {
    if (!review.review_id) return
    setBusyReviewId(review.review_id)
    try {
      await decideReview(review.review_id, {
        decision: 'confirmed',
        researcher: 'researcher',
      })
    } catch {
      // The parent displays the request error; keep the review action available.
    } finally {
      setBusyReviewId('')
    }
  }

  const submitEdit = async (review: ConceptReview) => {
    if (!review.review_id || !finalConcept.trim() || !finalCode) return
    setBusyReviewId(review.review_id)
    try {
      await decideReview(review.review_id, {
        decision: 'edited',
        approved_concept_text: finalConcept,
        approved_paradigm_category: finalCode,
        researcher: 'researcher',
      })
      setEditingId('')
    } catch {
      // Keep the edit form open when the parent reports a failed save.
    } finally {
      setBusyReviewId('')
    }
  }

  const openEdit = (review: ConceptReview) => {
    setFinalConcept(
      review.ai_formulation_status === 'needs_revision'
        ? review.ai_formulation_suggestion || review.original_concept_text
        : review.original_concept_text,
    )
    setFinalCode(
      review.ai_paradigm_status === 'needs_revision'
        ? (toParadigmStandard(review.ai_paradigm_suggestion) === 'UNKNOWN'
            ? ''
            : toParadigmStandard(review.ai_paradigm_suggestion))
        : (() => {
            const standard = toParadigmStandard(
              review.original_paradigm_categories[0]?.category,
            )
            return standard === 'UNKNOWN' ? '' : standard
          })(),
    )
    setEditingId(review.review_id || review.concept_id)
  }

  return (
    <div className="mt-8 space-y-4">
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
        <div className="border-b border-slate-200 px-4 py-4 sm:px-5">
          <h2 className="text-lg font-bold text-slate-950">
            بخش اول: ممیزی مفاهیم ۱ تا ۲۰
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            بازبینی علمی مفاهیم موجود و کدهای پارادایمی؛ مفاهیم نهایی فقط با تأیید یا اصلاح پژوهشگر ثبت می‌شوند.
          </p>
        </div>

        {reviews.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            هنوز مفهومی برای این نسخه ثبت نشده است.
          </div>
        ) : (
          <>
            <div className="space-y-3 p-3 sm:p-4">
              {visibleReviews.map((review, index) => {
                const rowKey = review.review_id || review.concept_id
                const editing = editingId === rowKey
                const busy = busyReviewId === rowKey
                const quote = verifiedQuote(review)
                const hasValidAssessmentAndEvidence =
                  Boolean(review.review_id) &&
                  review.ai_formulation_status !== null &&
                  review.ai_paradigm_status !== null &&
                  review.evidence_assessment === 'sufficient' &&
                  Boolean(quote)
                const canConfirm =
                  hasValidAssessmentAndEvidence &&
                  review.ai_formulation_status !== 'researcher_review_required' &&
                  review.ai_paradigm_status !== 'researcher_review_required'

                return (
                  <article
                    key={rowKey}
                    className="rounded-2xl border border-slate-200 bg-slate-50/40 p-4"
                  >
                    <header className="mb-3 flex items-center justify-between gap-3">
                      <p className="font-bold text-slate-900">
                        مفهوم {currentPage * PAGE_SIZE + index + 1}
                      </p>
                      <p className="text-xs text-slate-500">
                        شناسه مصاحبه <bdi dir="ltr">{review.interview_id}</bdi>
                        {' · '}شناسه مفهوم <bdi dir="ltr">{review.concept_id}</bdi>
                      </p>
                    </header>

                    <div className="grid gap-3 lg:grid-cols-2">
                      <section className="rounded-xl border border-slate-200 bg-white p-4">
                        <h3 className="font-bold text-slate-900">کد فعلی</h3>
                        <p className="mt-2 leading-7">{currentCode(review)}</p>

                        <h3 className="mt-4 font-bold text-slate-900">
                          کد پیشنهادی هوش مصنوعی
                        </h3>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <p className="leading-7">{proposedCode(review)}</p>
                          <span className="rounded-full bg-violet-50 px-2.5 py-1 text-xs text-violet-800">
                            {statusForProposal(review.ai_paradigm_status)}
                          </span>
                        </div>

                        <h3 className="mt-4 font-bold text-slate-900">
                          دلیل علمی پیشنهاد کد
                        </h3>
                        <p className="mt-2 leading-7 text-slate-700">
                          {review.ai_paradigm_reasoning ||
                            'دلیل علمی ارزیابی در دسترس نیست.'}
                        </p>
                      </section>

                      <section className="rounded-xl border border-slate-200 bg-white p-4">
                        <h3 className="font-bold text-slate-900">
                          مفهوم معنادار فعلی
                        </h3>
                        <p className="mt-2 leading-7">{review.original_concept_text}</p>

                        <h3 className="mt-4 font-bold text-slate-900">
                          مفهوم معنادار پیشنهادی هوش مصنوعی
                        </h3>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <p className="leading-7">{proposedConcept(review)}</p>
                          <span className="rounded-full bg-sky-50 px-2.5 py-1 text-xs text-sky-800">
                            {statusForProposal(review.ai_formulation_status)}
                          </span>
                        </div>

                        <h3 className="mt-4 font-bold text-slate-900">
                          دلیل علمی پیشنهاد مفهوم
                        </h3>
                        <p className="mt-2 leading-7 text-slate-700">
                          {review.ai_formulation_reasoning ||
                            'دلیل علمی ارزیابی در دسترس نیست.'}
                        </p>
                      </section>
                    </div>

                    <section className="mt-3 rounded-xl border border-emerald-100 bg-emerald-50/50 p-4">
                      <h3 className="font-bold text-slate-900">
                        متن دقیق مصاحبه پشتیبان ارزیابی
                      </h3>
                      {quote ? (
                        <blockquote className="mt-2 border-r-2 border-emerald-400 pr-3 leading-8">
                          «{quote}»
                          <span className="mt-1 block text-xs text-slate-500">
                            شناسه بند: <bdi dir="ltr">{review.evidence_passage_id}</bdi>
                          </span>
                        </blockquote>
                      ) : (
                        <p className="mt-2 text-sm text-amber-900">
                          نقل‌قول عین و معتبر در دسترس نیست؛ این مفهوم نیازمند بررسی پژوهشگر است.
                        </p>
                      )}
                    </section>

                    {editing ? (
                      <section className="mt-3 rounded-xl border border-brand-200 bg-white p-4">
                        <div className="grid gap-4 md:grid-cols-2">
                          <label className="text-sm font-bold text-slate-900">
                            کد نهایی
                            <select
                              aria-label="کد نهایی"
                              value={finalCode}
                              onChange={(event) => setFinalCode(event.target.value)}
                              className="mt-2 w-full rounded-lg border border-slate-300 bg-white p-2.5 font-normal"
                            >
                              <option value="" disabled>یکی از شش جایگاه را انتخاب کنید</option>
                              {Object.entries(CATEGORY_LABELS).map(([value, label]) => (
                                <option key={value} value={value}>{label}</option>
                              ))}
                            </select>
                          </label>
                          <label className="text-sm font-bold text-slate-900">
                            مفهوم معنادار نهایی
                            <textarea
                              aria-label="مفهوم معنادار نهایی"
                              value={finalConcept}
                              onChange={(event) => setFinalConcept(event.target.value)}
                              rows={3}
                              className="mt-2 w-full rounded-lg border border-slate-300 p-2.5 font-normal"
                            />
                          </label>
                        </div>
                        <button
                          type="button"
                          disabled={busy || !finalConcept.trim() || !finalCode}
                          onClick={() => void submitEdit(review)}
                          className="mt-3 rounded-lg bg-brand-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50"
                        >
                          ثبت
                        </button>
                      </section>
                    ) : null}

                    <footer className="mt-3 flex flex-wrap gap-3">
                      <button
                        type="button"
                        disabled={busy || !canConfirm}
                        onClick={() => void confirm(review)}
                        className="rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-bold text-white disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        تأیید
                      </button>
                      <button
                        type="button"
                        disabled={busy || !hasValidAssessmentAndEvidence}
                        onClick={() => openEdit(review)}
                        className="rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-bold text-slate-800"
                      >
                        اصلاح
                      </button>
                      {review.overall_review_status === 'researcher_approved' ? (
                        <span className="mr-auto self-center text-xs font-bold text-emerald-800">
                          نهایی‌شده با تصمیم پژوهشگر
                        </span>
                      ) : null}
                    </footer>
                  </article>
                )
              })}
            </div>

            <nav
              aria-label="صفحه‌بندی گزارش ممیزی"
              className="flex items-center justify-between border-t border-slate-200 px-4 py-3"
            >
              <span className="text-sm text-slate-600">
                صفحه {currentPage + 1} از {pageCount} ·{' '}
                ردیف‌های {currentPage * PAGE_SIZE + 1} تا{' '}
                {Math.min((currentPage + 1) * PAGE_SIZE, reviews.length)} از{' '}
                {reviews.length}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={currentPage === 0}
                  onClick={() => setPage(currentPage - 1)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
                >
                  قبلی
                </button>
                <button
                  type="button"
                  disabled={currentPage >= pageCount - 1}
                  onClick={() => setPage(currentPage + 1)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:opacity-50"
                >
                  بعدی
                </button>
              </div>
            </nav>
          </>
        )}
      </section>

      {selectedVersionId ? (
        <button
          type="button"
          onClick={() => void approveVersion()}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-bold text-white"
        >
          <CheckCircle2 size={17} />
          تأیید نسخه مرحله ۱
        </button>
      ) : null}
    </div>
  )
}
