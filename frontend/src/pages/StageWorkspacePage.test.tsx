import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import StageWorkspacePage from './StageWorkspacePage'
import AiSettingsPage from './AiSettingsPage'

const projectId = 'project-1'
const interviewId = 'interview-1'
const versionId = 'version-1'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderStageOne() {
  return render(
    <MemoryRouter initialEntries={[`/projects/${projectId}/stages/1`]}>
      <Routes>
        <Route
          path="/projects/:projectId/stages/:stageNumber"
          element={<StageWorkspacePage />}
        />
      </Routes>
    </MemoryRouter>,
  )
}

function renderStageTwo() {
  return render(
    <MemoryRouter initialEntries={[`/projects/${projectId}/stages/2`]}>
      <Routes>
        <Route
          path="/projects/:projectId/stages/:stageNumber"
          element={<StageWorkspacePage />}
        />
      </Routes>
    </MemoryRouter>,
  )
}

function makeReview(index: number, overrides: Record<string, unknown> = {}) {
  const conceptId = `concept-${index}`
  const passageId = `passage-${index}`
  return {
    review_id: `review-${index}`,
    interview_id: interviewId,
    concept_id: conceptId,
    source_key: `I01-C${String(index).padStart(4, '0')}`,
    sequence_no: index,
    original_concept_text: `صورت‌بندی دقیق مفهوم ${index}`,
    original_paradigm_categories: [{ id: `code-${index}`, category: 'context' }],
    ai_assessment: {},
    ai_status: 'acceptable',
    ai_formulation_status: 'approved_unchanged',
    ai_formulation_suggestion: null,
    ai_formulation_reasoning: 'صورت‌بندی وفادار به متن است.',
    ai_paradigm_status: 'approved_unchanged',
    ai_paradigm_suggestion: null,
    ai_paradigm_reasoning: 'شواهد از طبقه زمینه‌ای پشتیبانی می‌کند.',
    evidence_passage_id: passageId,
    evidence_quote: `نقل‌قول دقیق ${index}`,
    evidence_assessment: 'sufficient',
    evidence_reasoning: 'نقل‌قول در بند متن مصاحبه ثبت شده است.',
    formulation_decision: 'pending',
    paradigm_decision: 'pending',
    overall_review_status: 'pending',
    approved_paradigm_category: null,
    formulation_researcher_comment: null,
    paradigm_researcher_comment: null,
    formulation_reviewed_by: null,
    formulation_reviewed_at: null,
    paradigm_reviewed_by: null,
    paradigm_reviewed_at: null,
    researcher_decision: 'pending',
    approved_concept_text: null,
    approved_code_id: null,
    researcher_comment: null,
    reviewed_by: null,
    reviewed_at: null,
    original_codes: [],
    evidence: [{
      passage_id: passageId,
      source_key: `I01-R${String(index).padStart(4, '0')}`,
      passage_text: `بند کامل مصاحبه شامل نقل‌قول دقیق ${index} است.`,
      evidence_text: `نقل‌قول دقیق ${index}`,
    }],
    ...overrides,
  }
}

function renderStageOneWithReviews(
  reviews: unknown[],
  activeJob: unknown = null,
  executionMode: 'manual' | 'ai' = 'ai',
  manualResultsData?: unknown,
) {
  const manualPastes = new Map<string, Record<string, unknown>>()
  const savedResults = [
    ...((manualResultsData as { results?: Array<Record<string, unknown>> } | undefined)
      ?.results ?? []),
  ]
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.endsWith(`/projects/${projectId}/interviews`)) {
      return jsonResponse([{
        id: interviewId,
        project_id: projectId,
        interview_code: 'I01',
        title: null,
        metadata: {},
        created_at: '',
      }])
    }
    if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
      return jsonResponse([{
        id: versionId,
        project_id: projectId,
        stage_number: 1,
        scope_key: `interview:${interviewId}`,
        version_number: 1,
        status: 'draft',
        execution_mode: executionMode,
      }])
    }
    if (
      url.endsWith(`/versions/${versionId}/stage1-review-bundles`) &&
      init?.method === 'POST'
    ) {
      return jsonResponse({
        prompt_version: 'stage1-test',
        interview_id: interviewId,
        stage_version_id: versionId,
        bundles: [1, 2].map((bundleIndex) => ({
          id: `bundle-${bundleIndex}`,
          bundle_index: bundleIndex,
          prompt_version: 'stage1-test',
          concept_numbers: [bundleIndex],
          concept_count: 1,
          estimated_tokens: 10,
          oversized: false,
          complete_prompt: `پرامپت کامل بسته ${bundleIndex}`,
          complete_prompt_sha256: `hash-${bundleIndex}`,
          created_at: '',
        })),
      })
    }
    if (url.endsWith(`/versions/${versionId}/stage1-pastes`) && init?.method === 'POST') {
      const payload = JSON.parse(String(init.body))
      manualPastes.set(`paste-${payload.bundle_index}`, payload)
      return jsonResponse({
        paste_id: `paste-${payload.bundle_index}`,
        duplicate: false,
        raw_text: payload.raw_text,
        normalized_text: payload.raw_text,
        repair_log: [],
        parsed_payload: {},
        validation_report: {
          missing_numbers: [],
          fabricated_numbers: [],
          invalid_values: [],
        },
        status: 'parsed',
        created_at: '',
      })
    }
    if (url.includes(`/versions/${versionId}/stage1-pastes/`) && url.endsWith('/confirm')) {
      const pasteId = url.match(/stage1-pastes\/([^/]+)\/confirm$/)?.[1]
      const paste = pasteId ? manualPastes.get(pasteId) : undefined
      if (paste) {
        const existingIndex = savedResults.findIndex((result) =>
          result.bundle_id === paste.bundle_id &&
          result.concept_number === paste.bundle_index,
        )
        const payload = JSON.parse(String(init?.body))
        if (existingIndex >= 0 && !payload.replacement_confirmed) {
          return jsonResponse({
            skipped_existing_result_ids: [savedResults[existingIndex].id],
          })
        }
        const savedResult = {
          id: `result-${paste.bundle_index}`,
          concept_id: `concept-${paste.bundle_index}`,
          bundle_id: paste.bundle_id,
          concept_number: paste.bundle_index,
          original_concept_text: `مفهوم ${paste.bundle_index}`,
          original_paradigm_category: 'CAUSAL',
          proposed_concept_text: `مفهوم ${paste.bundle_index}`,
          proposed_paradigm_category: 'CAUSAL',
          proposal_reason: 'شاهد مصاحبه',
          model_status: 'unchanged',
          is_unknown: false,
          researcher_decision: 'pending',
          final_concept_text: null,
          final_paradigm_category: null,
          if_version: 'version-token',
          updated_at: '',
        }
        if (existingIndex >= 0) {
          savedResults[existingIndex] = savedResult
        } else {
          savedResults.push(savedResult)
        }
      }
      return jsonResponse({
        skipped_existing_result_ids: [],
        replaced_count: JSON.parse(String(init?.body)).replacement_confirmed ? 1 : 0,
      })
    }
    if (
      url.startsWith(`/projects/${projectId}/stage1-review-results/`) &&
      init?.method === 'PATCH'
    ) {
      return jsonResponse({ status: 'saved' })
    }
    if (url.endsWith(`/versions/${versionId}/stage1-review-results`)) {
      return jsonResponse(manualResultsData ?? {
        results: savedResults,
        lock: null,
        can_finalize: false,
      })
    }
    if (url.endsWith(`/versions/${versionId}/active-analysis-job`)) {
      return jsonResponse(activeJob)
    }
    if (url.endsWith(`/versions/${versionId}/concept-reviews`)) {
      return jsonResponse(reviews)
    }
    if (
      url.endsWith(`/concept-reviews/review-1`) &&
      init?.method === 'PATCH'
    ) {
      return jsonResponse({ status: 'saved' })
    }
    return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
  return renderStageOne()
}

describe('Stage and AI placeholders', () => {
  it('renders the stage route using project and stage IDs', () => {
    render(
      <MemoryRouter initialEntries={['/projects/project-1/stages/3']}>
        <Routes>
          <Route
            path="/projects/:projectId/stages/:stageNumber"
            element={<StageWorkspacePage />}
          />
        </Routes>
      </MemoryRouter>,
    )
    expect(screen.getByText('مخازن پارادایمی')).toBeInTheDocument()
  })

  describe('Stage 1 academic audit report', () => {
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it('renders the simplified Stage 01 review card and preserves exact concept text', async () => {
      renderStageOneWithReviews([makeReview(1)])

      expect(await screen.findByRole('heading', {
        name: 'بخش اول: ممیزی مفاهیم ۱ تا ۲۰',
      })).toBeInTheDocument()
      expect(screen.getByText('صورت‌بندی دقیق مفهوم 1')).toBeInTheDocument()
      expect(screen.getByText('کد فعلی')).toBeInTheDocument()
      expect(screen.getByText('کد پیشنهادی هوش مصنوعی')).toBeInTheDocument()
      expect(screen.getByText('مفهوم معنادار فعلی')).toBeInTheDocument()
      expect(screen.getByText('مفهوم معنادار پیشنهادی هوش مصنوعی')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'تأیید' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'اصلاح' })).toBeInTheDocument()
      expect(screen.getAllByText(/بدون تغییر/).length).toBeGreaterThan(0)
      expect(screen.getByText('«نقل‌قول دقیق 1»')).toBeInTheDocument()
    })

    it('shows pending assessments and Persian fallback values in the requested report layout', async () => {
      renderStageOneWithReviews([
        makeReview(1, {
          original_paradigm_categories: [{
            id: 'code-1',
            category: 'CAUSAL',
          }],
          ai_formulation_status: null,
          ai_formulation_suggestion: null,
          ai_formulation_reasoning: null,
          ai_paradigm_status: null,
          ai_paradigm_suggestion: null,
          ai_paradigm_reasoning: null,
          evidence_quote: null,
          evidence_passage_id: null,
        }),
      ])

      expect(await screen.findByText('شرایط علّی')).toBeInTheDocument()
      expect(screen.getAllByText('در انتظار ارزیابی هوش مصنوعی')).toHaveLength(2)
      expect(screen.getAllByText('در انتظار ارزیابی')).toHaveLength(2)
      expect(screen.getAllByText('دلیل علمی ارزیابی در دسترس نیست.')).toHaveLength(2)
      expect(screen.getByText(
        'نقل‌قول عین و معتبر در دسترس نیست؛ این مفهوم نیازمند بررسی پژوهشگر است.',
      )).toBeInTheDocument()
    })

    it('hides the audit report in manual mode and copies the generated prompt', async () => {
      const execCommand = vi.fn(() => true)
      const clipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, 'clipboard')
      const execCommandDescriptor = Object.getOwnPropertyDescriptor(document, 'execCommand')
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: undefined,
      })
      Object.defineProperty(document, 'execCommand', {
        configurable: true,
        value: execCommand,
      })

      try {
        renderStageOneWithReviews([makeReview(1)], null, 'manual')
        expect(await screen.findByRole('button', {
          name: 'اجرای مرحله به صورت دستی',
        })).toBeInTheDocument()
        expect(screen.queryByRole('heading', {
          name: 'بخش اول: ممیزی مفاهیم ۱ تا ۲۰',
        })).not.toBeInTheDocument()

        fireEvent.click(screen.getByRole('button', {
          name: 'اجرای مرحله به صورت دستی',
        }))
        const copyButtons = await screen.findAllByRole('button', {
          name: 'کپی پرامپت کامل',
        })
        fireEvent.click(copyButtons[0])

        expect(await screen.findByRole('button', { name: 'کپی شد' })).toBeInTheDocument()
        expect(execCommand).toHaveBeenCalledWith('copy')
        expect(document.body.querySelector('textarea[readonly]')).toBeNull()
      } finally {
        if (clipboardDescriptor) {
          Object.defineProperty(navigator, 'clipboard', clipboardDescriptor)
        } else {
          Reflect.deleteProperty(navigator, 'clipboard')
        }
        if (execCommandDescriptor) {
          Object.defineProperty(document, 'execCommand', execCommandDescriptor)
        } else {
          Reflect.deleteProperty(document, 'execCommand')
        }
      }
    })

    it('saves and closes each bundle output before opening the next one', async () => {
      renderStageOneWithReviews([makeReview(1)], null, 'manual')

      const firstOutput = await screen.findByRole('textbox', {
        name: 'خروجی پرامپت 1',
      })
      fireEvent.change(firstOutput, { target: { value: 'پاسخ بسته اول' } })
      fireEvent.click(screen.getByRole('button', {
        name: 'پردازش خروجی پرامپت 1',
      }))
      await screen.findByText('مفاهیم جاافتاده: ندارد')
      fireEvent.click(screen.getByRole('button', {
        name: 'تأیید و ثبت نتایج',
      }))
      const secondOutput = await screen.findByRole('textbox', {
        name: 'خروجی پرامپت 2',
      })
      expect(screen.queryByRole('textbox', {
        name: 'خروجی پرامپت 1',
      })).not.toBeInTheDocument()
      expect(secondOutput).toHaveValue('')
      fireEvent.change(secondOutput, { target: { value: 'پاسخ بسته دوم' } })
      fireEvent.click(screen.getByRole('button', {
        name: 'پردازش خروجی پرامپت 2',
      }))
      await screen.findByText('مفاهیم جاافتاده: ندارد')
      fireEvent.click(screen.getByRole('button', {
        name: 'تأیید و ثبت نتایج',
      }))

      await waitFor(() => {
        const pasteCalls = vi.mocked(fetch).mock.calls.filter(
          ([url, options]) =>
            String(url).endsWith(`/versions/${versionId}/stage1-pastes`) &&
            (options as RequestInit | undefined)?.method === 'POST',
        )
        expect(pasteCalls).toHaveLength(2)
        expect(pasteCalls.map(([, options]) => {
          const body = JSON.parse(String((options as RequestInit).body))
          return {
            raw_text: body.raw_text,
            bundle_id: body.bundle_id,
            bundle_index: body.bundle_index,
          }
        })).toEqual([
          {
            raw_text: 'پاسخ بسته اول',
            bundle_id: 'bundle-1',
            bundle_index: 1,
          },
          {
            raw_text: 'پاسخ بسته دوم',
            bundle_id: 'bundle-2',
            bundle_index: 2,
          },
        ])
      })
      expect(await screen.findByText(
        'خروجی همهٔ بسته‌ها ذخیره شده است؛ خروجی‌های ثبت‌شده بسته شده‌اند.',
      )).toBeInTheDocument()
      expect(screen.queryByRole('textbox', {
        name: 'خروجی پرامپت 2',
      })).not.toBeInTheDocument()
      expect(screen.queryByText('متن خام')).not.toBeInTheDocument()
      expect(screen.queryByText('متن پاک‌سازی‌شده')).not.toBeInTheDocument()
    })

    it('shows paradigm codes and review reasons in Persian in manual results', async () => {
      renderStageOneWithReviews([makeReview(1)], null, 'manual', {
        results: [{
          id: 'manual-result-1',
          concept_id: 'concept-1',
          bundle_id: 'bundle-1',
          concept_number: 1,
          original_concept_text: 'مفهوم اولیه',
          original_paradigm_category: 'CAUSAL',
          proposed_concept_text: 'مفهوم پیشنهادی',
          proposed_paradigm_category: 'CONTEXT',
          proposal_reason: 'شواهد از کد زمینه‌ای پشتیبانی می‌کند.',
          model_status: 'suggested',
          is_unknown: false,
          researcher_decision: 'pending',
          final_concept_text: null,
          final_paradigm_category: null,
          if_version: 'v1',
          updated_at: '',
        }],
        lock: null,
        can_finalize: false,
      })

      expect(await screen.findByText('شرایط علّی')).toBeInTheDocument()
      expect(screen.getByText('شرایط زمینه‌ای')).toBeInTheDocument()
      expect(screen.getByText('پیشنهاد اصلاح')).toBeInTheDocument()
      expect(screen.getByText('وضعیت کد:').parentElement).toHaveTextContent(
        'نیازمند اصلاح',
      )
      expect(
        screen.getByText('دلیل تصمیم با استناد به متن مصاحبه:').parentElement,
      ).toHaveTextContent('شواهد از کد زمینه‌ای پشتیبانی می‌کند.')
      expect(screen.queryByText('CAUSAL')).not.toBeInTheDocument()
      expect(screen.queryByText('CONTEXT')).not.toBeInTheDocument()
    })

    it('allows reopening a saved prompt bundle and confirms replacing its output', async () => {
      renderStageOneWithReviews([makeReview(1)], null, 'manual', {
        results: [{
          id: 'manual-result-1',
          concept_id: 'concept-1',
          bundle_id: 'bundle-1',
          concept_number: 1,
          original_concept_text: 'مفهوم اولیه',
          original_paradigm_category: 'CAUSAL',
          proposed_concept_text: 'مفهوم پیشنهادی',
          proposed_paradigm_category: 'CONTEXT',
          proposal_reason: 'شاهد مصاحبه',
          model_status: 'suggested',
          is_unknown: false,
          researcher_decision: 'pending',
          final_concept_text: null,
          final_paradigm_category: null,
          if_version: 'v1',
          updated_at: '',
        }],
        lock: null,
        can_finalize: false,
      })

      fireEvent.click(await screen.findByRole('button', {
        name: 'بازگشایی بسته 1 برای اصلاح',
      }))
      expect(await screen.findByText('پرامپت کامل بسته 1')).toBeInTheDocument()
      fireEvent.change(screen.getByRole('textbox', { name: 'خروجی پرامپت 1' }), {
        target: { value: 'پاسخ اصلاح‌شده' },
      })
      fireEvent.click(screen.getByRole('button', { name: 'پردازش خروجی پرامپت 1' }))
      fireEvent.click(await screen.findByRole('button', { name: 'تأیید و ثبت نتایج' }))

      const replaceButton = await screen.findByRole('button', { name: 'جایگزین کن (1)' })
      fireEvent.click(replaceButton)

      await waitFor(() => {
        const confirmCalls = vi.mocked(fetch).mock.calls.filter(
          ([url, options]) =>
            String(url).endsWith('/confirm') &&
            (options as RequestInit | undefined)?.method === 'POST',
        )
        expect(confirmCalls).toHaveLength(2)
        expect(JSON.parse(String((confirmCalls[1][1] as RequestInit).body)))
          .toMatchObject({ replacement_confirmed: true })
      })
    })

    it('saves accept, keep-original, and manual-edit decisions when an interview was unlocked', async () => {
      renderStageOneWithReviews([makeReview(1)], null, 'manual', {
        results: [{
          id: 'manual-result-1',
          concept_id: 'concept-1',
          bundle_id: 'bundle-1',
          concept_number: 1,
          original_concept_text: 'مفهوم اولیه',
          original_paradigm_category: 'CAUSAL',
          proposed_concept_text: 'مفهوم پیشنهادی',
          proposed_paradigm_category: 'CONTEXT',
          proposal_reason: 'شاهد مصاحبه',
          model_status: 'suggested',
          is_unknown: false,
          researcher_decision: 'pending',
          final_concept_text: null,
          final_paradigm_category: null,
          if_version: 'v1',
          updated_at: '',
        }],
        lock: { status: 'unlocked' },
        can_finalize: false,
      })

      fireEvent.click(await screen.findByRole('button', { name: 'پذیرش پیشنهاد' }))
      fireEvent.click(screen.getByRole('button', { name: 'حفظ مقدار اولیه' }))
      fireEvent.click(screen.getByRole('button', { name: 'ویرایش دستی' }))
      fireEvent.change(screen.getByRole('combobox', { name: 'کد نهایی' }), {
        target: { value: 'CONSEQUENCE' },
      })
      fireEvent.change(screen.getByRole('textbox', { name: 'مفهوم نهایی' }), {
        target: { value: 'مفهوم ویرایش‌شده' },
      })
      fireEvent.click(screen.getByRole('button', { name: 'ثبت ویرایش' }))

      await waitFor(() => {
        const decisionCalls = vi.mocked(fetch).mock.calls.filter(
          ([url, options]) =>
            String(url).endsWith('/stage1-review-results/manual-result-1') &&
            (options as RequestInit | undefined)?.method === 'PATCH',
        )
        expect(decisionCalls).toHaveLength(3)
        expect(decisionCalls.map(([, options]) =>
          JSON.parse(String((options as RequestInit).body)).decision,
        )).toEqual(['accepted_ai', 'kept_original', 'modified'])
        expect(JSON.parse(String((decisionCalls[2][1] as RequestInit).body)))
          .toMatchObject({
            final_concept_text: 'مفهوم ویرایش‌شده',
            final_paradigm_category: 'CONSEQUENCE',
          })
      })
    })

    it('sends Confirm and Edit decisions with the final values through the review API', async () => {
      renderStageOneWithReviews([makeReview(1)])

      fireEvent.click(await screen.findByRole('button', { name: 'اصلاح' }))
      const codeField = screen.getByRole('combobox', { name: 'کد نهایی' })
      const conceptField = screen.getByRole('textbox', { name: 'مفهوم معنادار نهایی' })
      expect(codeField).toHaveValue('CONTEXT')
      expect(conceptField).toHaveValue('صورت‌بندی دقیق مفهوم 1')
      fireEvent.change(codeField, { target: { value: 'CONSEQUENCE' } })
      fireEvent.change(conceptField, { target: { value: 'صورت‌بندی ویرایش‌شده' } })
      fireEvent.click(screen.getByRole('button', { name: 'ثبت' }))

      await waitFor(() => {
        const patchCall = vi.mocked(fetch).mock.calls.find(
          ([url, options]) =>
            String(url).endsWith('/concept-reviews/review-1') &&
            (options as RequestInit | undefined)?.method === 'PATCH',
        )
        expect(patchCall).toBeDefined()
        if (!patchCall) throw new Error('Edit request was not sent')
        expect(JSON.parse(String((patchCall[1] as RequestInit).body))).toMatchObject({
          decision: 'edited',
          approved_concept_text: 'صورت‌بندی ویرایش‌شده',
          approved_paradigm_category: 'CONSEQUENCE',
        })
      })

      fireEvent.click(screen.getByRole('button', { name: 'تأیید' }))
      await waitFor(() => {
        const confirmCall = vi.mocked(fetch).mock.calls.find(
          ([url, options]) =>
            String(url).endsWith('/concept-reviews/review-1') &&
            (options as RequestInit | undefined)?.method === 'PATCH' &&
            JSON.parse(String((options as RequestInit).body)).decision === 'confirmed',
        )
        expect(confirmCall).toBeDefined()
      })
    })

    it('restores an active job and prevents starting a duplicate analysis', async () => {
      renderStageOneWithReviews([makeReview(1)], {
        job: {
          id: 'existing-job',
          status: 'running',
          total_batches: 2,
          completed_batches: 0,
          failed_batches: 1,
          provider: 'groq',
          model_name: 'test-model',
          prompt_version: 'stage1-2.0',
          started_at: null,
          finished_at: null,
        },
        batches: [{
          id: 'batch-1',
          batch_index: 1,
          status: 'failed',
          attempt_count: 3,
          max_attempts: 3,
          input_payload: {},
          parsed_response: null,
          error_message: 'quota',
          next_retry_at: null,
          started_at: null,
          finished_at: null,
        }],
        progress: {
          total: 2,
          queued: 1,
          running: 0,
          completed: 0,
          failed: 1,
          percent: 0,
        },
      })

      expect(await screen.findByText(/existing-job/)).toBeInTheDocument()
      expect(screen.getByText('در حال اجرا')).toBeInTheDocument()
      expect(screen.getByText(/سهمیه یا اعتبار ارائه‌دهنده/)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'اجرا با API هوش مصنوعی' })).toBeDisabled()
    })

    it('paginates without omitting concepts beyond the first 20', async () => {
      renderStageOneWithReviews(
        Array.from({ length: 21 }, (_, index) => makeReview(index + 1)),
      )

      expect(await screen.findByText('صورت‌بندی دقیق مفهوم 20')).toBeInTheDocument()
      expect(screen.queryByText('صورت‌بندی دقیق مفهوم 21')).not.toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: 'بعدی' }))
      expect(await screen.findByText('صورت‌بندی دقیق مفهوم 21')).toBeInTheDocument()
      expect(screen.getByText(/ردیف‌های 21 تا 21 از 21/)).toBeInTheDocument()
    })

    it('handles incomplete assessments and rejects quotes absent from their passage', async () => {
      renderStageOneWithReviews([
        makeReview(1),
        makeReview(2, {
          ai_formulation_status: 'needs_revision',
          ai_formulation_suggestion: 'صورت‌بندی پیشنهادی',
          ai_formulation_reasoning: null,
          ai_paradigm_status: null,
          ai_paradigm_suggestion: null,
          ai_paradigm_reasoning: null,
          evidence_quote: 'نقل‌قول ساختگی',
        }),
      ])

      expect(await screen.findByText('در انتظار ارزیابی هوش مصنوعی')).toBeInTheDocument()
      expect(screen.getAllByText(/نقل‌قول عین و معتبر در دسترس نیست/)).toHaveLength(1)
      expect(screen.getAllByRole('button', { name: 'تأیید' })[1]).toBeDisabled()
    })

    it('keeps concepts without a review record visible and shows only exact linked evidence', async () => {
      renderStageOneWithReviews([
        makeReview(1, {
          review_id: null,
          ai_formulation_status: null,
          ai_formulation_suggestion: null,
          ai_formulation_reasoning: null,
          ai_paradigm_status: null,
          ai_paradigm_suggestion: null,
          ai_paradigm_reasoning: null,
          evidence_quote: null,
          evidence_assessment: null,
        }),
      ])

      expect(await screen.findByText('صورت‌بندی دقیق مفهوم 1')).toBeInTheDocument()
      expect(screen.getAllByText('در انتظار ارزیابی هوش مصنوعی').length).toBeGreaterThan(0)
      expect(screen.getByRole('button', { name: 'اصلاح' })).toBeDisabled()
    })
  })

  it('renders the global AI settings placeholder', () => {
    render(
      <MemoryRouter initialEntries={['/settings/ai']}>
        <Routes>
          <Route path="/settings/ai" element={<AiSettingsPage />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(
      screen.getByRole('heading', { name: 'تنظیمات هوش مصنوعی' }),
    ).toBeInTheDocument()
  })
})

describe('Stage 1 analysis start', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  describe('Stage 2 input and decisions', () => {
    afterEach(() => {
      vi.unstubAllGlobals()
    })

    it('requires explicit code confirmation and snapshots only selected IDs', async () => {
      const codeId = 'code-source-1'
      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method || 'GET'

        if (url.endsWith(`/projects/${projectId}/interviews`)) {
          return jsonResponse([{
            id: interviewId,
            project_id: projectId,
            interview_code: 'I01',
            title: 'مصاحبه نخست',
            metadata: {},
            created_at: '',
          }])
        }
        if (url.includes(`/stages/2/versions?scope_key=interview%3A${interviewId}`)) {
          return jsonResponse([{
            id: versionId,
            project_id: projectId,
            stage_number: 2,
            scope_key: `interview:${interviewId}`,
            version_number: 1,
            status: 'draft',
          }])
        }
        if (url.endsWith(`/versions/${versionId}/axial-coding`)) {
          return jsonResponse({ detail: 'Not found' }, 404)
        }
        if (url.includes(`/versions/${versionId}/stage2-input?interview_id=`)) {
          return jsonResponse({
            project_id: projectId,
            stage_version_id: versionId,
            stage1_version_id: 'stage1-approved',
            interview_id: interviewId,
            passage_count: 7,
            concept_count: 3,
            code_count: 1,
            codes: [{
              id: codeId,
              code_text: 'کد تأییدشده',
              description: null,
              concept_ids: ['concept-1'],
              concept_source_keys: ['I01-C0001'],
            }],
          })
        }
        if (method === 'POST' && url.endsWith('/analysis-jobs')) {
          return jsonResponse({ job_id: 'job-1', status: 'queued' }, 201)
        }
        if (method === 'POST' && url.endsWith('/analysis-jobs/job-1/run')) {
          return jsonResponse({ job_id: 'job-1', status: 'started' })
        }
        return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
      })
      vi.stubGlobal('fetch', fetchMock)

      renderStageTwo()
      fireEvent.click(await screen.findByRole('button', { name: 'شروع تحلیل' }))

      const dialog = await screen.findByRole('dialog')
      expect(dialog).toHaveTextContent(/مفاهیم تأییدشده:\s*3/)
      expect(dialog).toHaveTextContent(/کدهای انتخاب‌شده:\s*1\s*از 1/)
      expect(dialog).toHaveTextContent(/بخش‌های متن مصاحبه:\s*7/)
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false)

      fireEvent.click(screen.getByRole('button', { name: 'تأیید کدها و آغاز تحلیل' }))
      await waitFor(() => {
        const createCall = fetchMock.mock.calls.find(
          ([input, init]) =>
            String(input).endsWith('/analysis-jobs') && init?.method === 'POST',
        )
        expect(createCall).toBeDefined()
        expect(JSON.parse(String(createCall?.[1]?.body))).toMatchObject({
          stage_version_id: versionId,
          interview_id: interviewId,
          approved_code_ids: [codeId],
        })
      })
      expect(fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith('/analysis-jobs/job-1/run') &&
          init?.method === 'POST',
      )).toBe(true)
    })

    it('renders persisted summaries and sends text and paradigm decisions separately', async () => {
      const axial = {
        id: 'proposal-1',
        project_id: projectId,
        stage_version_id: versionId,
        interview_id: interviewId,
        central_phenomenon: 'پدیده پیشنهادی',
        ai_assessment: {},
        ai_status: 'acceptable',
        source_concept_ids: ['concept-1'],
        source_code_ids: [],
        source_code_links: [],
        evidence_links: [],
        central_phenomenon_source_concept_ids: ['concept-1'],
        central_phenomenon_source_code_ids: [],
        central_phenomenon_source_code_links: [],
        researcher_decision: 'pending',
        approved_central_phenomenon: null,
        categories: [{
          category_id: 'item-1',
          item_type: 'category',
          parent_item_id: null,
          category_type: 'context',
          approved_category_type: null,
          proposed_text: 'مقوله پیشنهادی',
          description: null,
          abstraction_level: 0,
          source_concept_ids: ['concept-1'],
          source_code_ids: [],
          source_code_links: [],
          evidence_links: [{
            concept_id: 'concept-1',
            passage_id: 'passage-1',
            evidence_quote: 'نقل‌قول دقیق',
          }],
          ai_assessment: {},
          ai_status: 'acceptable',
          paradigm_ai_status: 'acceptable',
          paradigm_decision: 'pending',
          paradigm_researcher_comment: null,
          paradigm_reviewed_by: null,
          paradigm_reviewed_at: null,
          researcher_decision: 'pending',
          approved_text: null,
          researcher_comment: null,
          reviewed_by: null,
          reviewed_at: null,
        }],
        unassigned_inputs: [],
        summary: {
          category_count: 1,
          subcategory_count: 0,
          property_count: 0,
          dimension_count: 0,
          pending_item_decisions: 1,
          pending_paradigm_decisions: 1,
          unassigned_count: 0,
          pending_unassigned_decisions: 0,
        },
      }
      const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        if (url.endsWith(`/projects/${projectId}/interviews`)) {
          return jsonResponse([{
            id: interviewId,
            project_id: projectId,
            interview_code: 'I01',
            title: null,
            metadata: {},
            created_at: '',
          }])
        }
        if (url.includes(`/stages/2/versions?scope_key=interview%3A${interviewId}`)) {
          return jsonResponse([{
            id: versionId,
            project_id: projectId,
            stage_number: 2,
            scope_key: `interview:${interviewId}`,
            version_number: 1,
            status: 'draft',
          }])
        }
        if (url.endsWith(`/versions/${versionId}/axial-coding`)) {
          return jsonResponse(axial)
        }
        if (init?.method === 'PATCH') return jsonResponse({ status: 'saved' })
        return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
      })
      vi.stubGlobal('fetch', fetchMock)

      renderStageTwo()
      expect(await screen.findByText('مقوله‌ها: 1')).toBeInTheDocument()
      expect(screen.getByText(/تصمیم‌های باز: 2/)).toBeInTheDocument()
      fireEvent.click(screen.getByText('شواهد و بازبینی مستقل'))
      fireEvent.click(screen.getByRole('button', { name: 'تأیید متن' }))
      fireEvent.click(screen.getByRole('button', { name: 'تأیید طبقه‌بندی' }))

      await waitFor(() => {
        const calls = fetchMock.mock.calls.filter(([, init]) => init?.method === 'PATCH')
        expect(calls).toHaveLength(2)
        expect(String(calls[0][0])).toContain('/axial-coding/categories/item-1/decision')
        expect(JSON.parse(String(calls[0][1]?.body))).toMatchObject({
          decision: 'accepted',
        })
        expect(String(calls[1][0])).toContain('/axial-coding/items/item-1/classification')
        expect(JSON.parse(String(calls[1][1]?.body))).toMatchObject({
          decision: 'accepted',
        })
      })
    })
  })

  it('enables analysis for a selected interview and creates a scoped version and job', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'

      if (url.endsWith(`/projects/${projectId}/interviews`)) {
        return jsonResponse([
          {
            id: interviewId,
            project_id: projectId,
            interview_code: 'I01',
            title: null,
            metadata: {},
            created_at: '',
          },
        ])
      }
      if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
        return jsonResponse([])
      }
      if (url.endsWith(`/interviews/${interviewId}/analysis-input`)) {
        return jsonResponse({
          summary: {
            passages_count: 1,
            concepts_count: 1,
            concepts_without_evidence: 0,
          },
        })
      }
      if (url.endsWith('/settings/ai')) {
        return jsonResponse({
          configured: true,
          provider: 'groq',
          model: 'model-1',
          has_api_key: true,
        })
      }
      if (method === 'POST' && url.endsWith(`/stages/1/versions`)) {
        return jsonResponse({
          id: versionId,
          project_id: projectId,
          stage_number: 1,
          scope_key: `interview:${interviewId}`,
          version_number: 1,
          status: 'draft',
        }, 201)
      }
      if (url.endsWith(`/versions/${versionId}/concept-reviews`)) {
        return jsonResponse([])
      }
      if (method === 'POST' && url.endsWith('/analysis-jobs')) {
        return jsonResponse({ job_id: 'job-1', status: 'queued' }, 201)
      }
      if (method === 'POST' && url.endsWith('/analysis-jobs/job-1/run')) {
        return jsonResponse({ job_id: 'job-1', status: 'started' })
      }
      return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderStageOne()

    const startButton = await screen.findByRole('button', { name: 'اجرا با API هوش مصنوعی' })
    await waitFor(() => expect(startButton).toBeEnabled())
    expect(screen.queryByRole('heading', {
      name: 'بخش اول: ممیزی مفاهیم ۱ تا ۲۰',
    })).not.toBeInTheDocument()
    fireEvent.click(startButton)

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/analysis-jobs'),
        expect.objectContaining({ method: 'POST' }),
      )
    })
    const createJobCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        String(input).endsWith('/analysis-jobs') && init?.method === 'POST',
    )
    expect(createJobCall).toBeDefined()
    const jobPayload = JSON.parse(String(createJobCall?.[1]?.body))
    expect(jobPayload).toMatchObject({
      stage_version_id: versionId,
      interview_id: interviewId,
    })
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith('/analysis-jobs/job-1/run') &&
          init?.method === 'POST',
      ),
    ).toBe(true)
    expect(
      fetchMock.mock.calls.some(([input]) =>
        String(input).includes(`scope_key=interview%3A${interviewId}`),
      ),
    ).toBe(true)
    expect(await screen.findByRole('heading', {
      name: 'بخش اول: ممیزی مفاهیم ۱ تا ۲۰',
    })).toBeInTheDocument()
  })

  it('explains that concepts are missing and does not create an empty version', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith(`/projects/${projectId}/interviews`)) {
        return jsonResponse([
          {
            id: interviewId,
            project_id: projectId,
            interview_code: 'I01',
            title: null,
            metadata: {},
            created_at: '',
          },
        ])
      }
      if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
        return jsonResponse([])
      }
      if (url.endsWith(`/interviews/${interviewId}/analysis-input`)) {
        return jsonResponse({
          summary: {
            passages_count: 1,
            concepts_count: 0,
            concepts_without_evidence: 0,
          },
        })
      }
      if (url.endsWith('/settings/ai')) {
        return jsonResponse({
          configured: true,
          provider: 'groq',
          model: 'model-1',
          has_api_key: true,
        })
      }
      return jsonResponse({ detail: 'Unexpected request' }, 404)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderStageOne()
    fireEvent.click(await screen.findByRole('button', { name: 'اجرا با API هوش مصنوعی' }))

    expect(
      await screen.findByText('برای این مصاحبه هنوز مفهومی ثبت نشده است.'),
    ).toBeInTheDocument()
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith('/stages/1/versions') &&
          init?.method === 'POST',
      ),
    ).toBe(false)
  })
})

describe('Stage 1 independent researcher decisions', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('submits formulation and paradigm decisions independently', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'
      if (url.endsWith(`/projects/${projectId}/interviews`)) {
        return jsonResponse([{
          id: interviewId,
          project_id: projectId,
          interview_code: 'I01',
          title: null,
          metadata: {},
          created_at: '',
        }])
      }
      if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
        return jsonResponse([{
          id: versionId,
          project_id: projectId,
          stage_number: 1,
          scope_key: `interview:${interviewId}`,
          version_number: 1,
          status: 'draft',
          execution_mode: 'ai',
        }])
      }
      if (url.endsWith(`/versions/${versionId}/concept-reviews`)) {
        return jsonResponse([{
          review_id: 'review-1',
          interview_id: interviewId,
          concept_id: 'concept-1',
          source_key: 'I01-C0001',
          sequence_no: 1,
          original_concept_text: 'مفهوم اولیه',
          original_paradigm_categories: [{ id: 'code-1', category: 'context' }],
          ai_assessment: {},
          ai_status: 'needs_revision',
          ai_formulation_status: 'needs_revision',
          ai_formulation_suggestion: 'صورت‌بندی پیشنهادی',
          ai_formulation_reasoning: 'دلیل صورت‌بندی',
          ai_paradigm_status: 'needs_revision',
          ai_paradigm_suggestion: 'context',
          ai_paradigm_reasoning: 'دلیل طبقه‌بندی',
          evidence_passage_id: 'passage-1',
          evidence_quote: 'نقل‌قول دقیق',
          evidence_assessment: 'sufficient',
          evidence_reasoning: 'دلیل شاهد',
          formulation_decision: 'pending',
          paradigm_decision: 'pending',
          approved_paradigm_category: null,
          researcher_decision: 'pending',
          approved_concept_text: null,
          approved_code_id: null,
          researcher_comment: null,
          reviewed_by: null,
          reviewed_at: null,
          original_codes: [],
          evidence: [{
            passage_id: 'passage-1',
            source_key: 'I01-R0001',
            passage_text: 'بند کامل مصاحبه و نقل‌قول دقیق',
            evidence_text: 'نقل‌قول دقیق',
          }],
        }])
      }
      if (method === 'PATCH' && url.endsWith('/concept-reviews/review-1')) {
        return jsonResponse({ status: 'saved' })
      }
      return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderStageOne()
    fireEvent.click(await screen.findByRole('button', { name: 'تأیید' }))
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(true)
    })
    await waitFor(() => {
      const decisions = fetchMock.mock.calls
        .filter(([, init]) => init?.method === 'PATCH')
        .map(([, init]) => JSON.parse(String(init?.body)))
      expect(decisions).toEqual([
        expect.objectContaining({ decision: 'confirmed', researcher: 'researcher' }),
      ])
      expect(decisions[0]).not.toHaveProperty('dimension')
    })
  })

  it('opens exactly the final code and final concept fields and submits edits', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method || 'GET'
      if (url.endsWith(`/projects/${projectId}/interviews`)) {
        return jsonResponse([{
          id: interviewId,
          project_id: projectId,
          interview_code: 'I01',
          title: null,
          metadata: {},
          created_at: '',
        }])
      }
      if (url.includes(`/stages/1/versions?scope_key=interview%3A${interviewId}`)) {
        return jsonResponse([{
          id: versionId,
          project_id: projectId,
          stage_number: 1,
          scope_key: `interview:${interviewId}`,
          version_number: 1,
          status: 'draft',
          execution_mode: 'ai',
        }])
      }
      if (url.endsWith(`/versions/${versionId}/concept-reviews`)) {
        return jsonResponse([{
          ...makeReview(1, {
            ai_formulation_status: 'needs_revision',
            ai_formulation_suggestion: 'صورت‌بندی پیشنهادی',
            ai_paradigm_status: 'needs_revision',
            ai_paradigm_suggestion: 'context',
          }),
        }])
      }
      if (method === 'PATCH' && url.endsWith('/concept-reviews/review-1')) {
        return jsonResponse({ status: 'saved' })
      }
      return jsonResponse({ detail: `Unexpected request: ${url}` }, 404)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderStageOne()
    fireEvent.click(await screen.findByRole('button', { name: 'اصلاح' }))

    expect(screen.getByRole('combobox', { name: 'کد نهایی' })).toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'مفهوم معنادار نهایی' })).toHaveValue(
      'صورت‌بندی پیشنهادی',
    )
    fireEvent.change(
      screen.getByRole('textbox', { name: 'مفهوم معنادار نهایی' }),
      { target: { value: 'صورت‌بندی نهایی ویرایش‌شده پژوهشگر' } },
    )
    fireEvent.change(screen.getByRole('combobox', { name: 'کد نهایی' }), {
      target: { value: 'CONSEQUENCE' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'ثبت' }))

    await waitFor(() => {
      const editPayload = fetchMock.mock.calls
        .filter(([, init]) => init?.method === 'PATCH')
        .map(([, init]) => JSON.parse(String(init?.body)))
      expect(editPayload).toEqual([
        expect.objectContaining({
          decision: 'edited',
          approved_concept_text: 'صورت‌بندی نهایی ویرایش‌شده پژوهشگر',
          approved_paradigm_category: 'CONSEQUENCE',
          researcher: 'researcher',
        }),
      ])
    })
  })
})
