export type Project = {
  id: string
  project_code: string
  name: string
  description: string | null
  status: 'active' | 'archived'
  created_at: string
  updated_at: string
}

export type CreateProjectPayload = {
  project_code: string
  name: string
  description?: string | null
}

export type Interview = {
  id: string
  project_id: string
  interview_code: string
  title: string | null
  metadata: Record<string, unknown> | null
  created_at: string
}

export type StageVersion = {
  id: string
  project_id: string
  stage_number: number
  scope_key: string
  version_number: number
  status: 'draft' | 'under_review' | 'approved' | 'rejected' | 'stale' | 'failed'
  created_by: string | null
  approved_by: string | null
  approved_at: string | null
  created_at: string
  notes: string | null
  execution_mode?: 'manual' | 'ai' | null
}

export type InterviewAnalysisConcept = {
  id: string
  source_key: string
  concept_text: string
  sequence_no: number
  codes: Array<{
    id: string
    code_text: string
    description: string | null
  }>
  evidence: Array<{
    passage_id: string
    passage_source_key: string
    passage_sequence_no: number
    passage_text: string
    evidence_text: string
  }>
}

export type InterviewAnalysisInput = {
  project_id: string
  interview: Interview
  summary: {
    passages_count: number
    concepts_count: number
    concepts_without_codes: number
    concepts_without_evidence: number
  }
  passages: Array<{
    id: string
    source_key: string
    passage_text: string
    sequence_no: number
  }>
  concepts: InterviewAnalysisConcept[]
  table_rows: Array<{
    word_row: number
    interview_text: string | null
    concept_text: string | null
    codes: string[]
    source_passage_id: string | null
    source_passage_key: string | null
  }>
}

export type ConceptReview = {
  review_id: string | null
  interview_id: string
  concept_id: string
  ai_assessment: Record<string, unknown>
  ai_status: string
  ai_formulation_status:
    | 'approved_unchanged'
    | 'needs_revision'
    | 'researcher_review_required'
    | null
  ai_formulation_suggestion: string | null
  ai_formulation_reasoning: string | null
  ai_paradigm_status:
    | 'approved_unchanged'
    | 'needs_revision'
    | 'researcher_review_required'
    | null
  ai_paradigm_suggestion: string | null
  ai_paradigm_reasoning: string | null
  evidence_passage_id: string | null
  evidence_quote: string | null
  evidence_assessment: 'sufficient' | 'insufficient' | 'source_not_found' | null
  evidence_reasoning: string | null
  original_paradigm_categories: Array<{
    id: string
    category: string
  }>
  formulation_decision: string
  paradigm_decision: string
  overall_review_status: string
  approved_paradigm_category: string | null
  formulation_researcher_comment: string | null
  paradigm_researcher_comment: string | null
  formulation_reviewed_by: string | null
  formulation_reviewed_at: string | null
  paradigm_reviewed_by: string | null
  paradigm_reviewed_at: string | null
  researcher_decision: string
  approved_concept_text: string | null
  approved_code_id: string | null
  researcher_comment: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  source_key: string
  sequence_no: number
  original_concept_text: string
  original_codes: Array<{
    id: string
    code_text: string
    description: string | null
  }>
  evidence: Array<{
    passage_id: string
    source_key: string
    passage_text: string
    evidence_text: string | null
  }>
}

export type AnalysisJob = {
  id: string
  status: string
  total_batches: number
  completed_batches: number
  failed_batches: number
  provider: string
  model_name: string
  prompt_version: string
  started_at: string | null
  finished_at: string | null
}

export type AnalysisJobResponse = {
  job: AnalysisJob
  batches: Array<{
    id: string
    batch_index: number
    status: string
    attempt_count: number
    max_attempts: number
    input_payload: Record<string, unknown>
    parsed_response: Record<string, unknown> | null
    error_message: string | null
    next_retry_at: string | null
    started_at: string | null
    finished_at: string | null
  }>
  progress: {
    total: number
    queued: number
    running: number
    completed: number
    failed: number
    percent: number
  }

}

export type Stage1ReviewBundle = {
  id: string
  bundle_index: number
  prompt_version: string
  concept_numbers: number[]
  concept_count: number
  estimated_tokens: number
  oversized: boolean
  complete_prompt: string
  complete_prompt_sha256: string
  created_at: string
}

export type Stage1ReviewBundles = {
  prompt_version: string
  interview_id: string
  stage_version_id: string
  bundles: Stage1ReviewBundle[]
}

export type Stage1ManualPreview = {
  paste_id: string
  duplicate: boolean
  raw_text: string
  normalized_text: string
  repair_log: Array<Record<string, unknown>>
  parsed_payload: Record<string, unknown>
  validation_report: Record<string, unknown>
  status: string
  created_at: string
}

export type Stage1ReviewResult = {
  id: string
  concept_id: string
  bundle_id: string | null
  concept_number: number | null
  original_concept_text: string
  original_paradigm_category: string | null
  proposed_concept_text: string | null
  proposed_paradigm_category: string | null
  proposal_reason: string
  model_status: 'unchanged' | 'suggested' | 'unsure' | 'not_reviewed' | 'needs_review'
  is_unknown: boolean
  researcher_decision: string
  final_concept_text: string | null
  final_paradigm_category: string | null
  if_version: string | null
  updated_at: string
}

export type Stage1ManualResults = {
  results: Stage1ReviewResult[]
  lock: Record<string, unknown> | null
  can_finalize: boolean
}

export type AxialCategory = {
  category_id: string
  item_type: 'category' | 'subcategory' | 'property' | 'dimension'
  parent_item_id: string | null
  category_type: string | null
  approved_category_type: string | null
  proposed_text: string
  description: string | null
  abstraction_level: number
  source_concept_ids: string[]
  source_code_ids: string[]
  source_code_links: Array<{ concept_id: string; code_id: string }>
  evidence_links: Array<Record<string, unknown>>
  central_phenomenon_source_concept_ids: string[]
  central_phenomenon_source_code_ids: string[]
  central_phenomenon_source_code_links: Array<{
    concept_id: string
    code_id: string
  }>
  ai_assessment: Record<string, unknown>
  ai_status: string
  paradigm_ai_status: string | null
  paradigm_ai_assessment: Record<string, unknown>
  paradigm_decision: string | null
  paradigm_researcher_comment: string | null
  paradigm_reviewed_by: string | null
  paradigm_reviewed_at: string | null
  researcher_decision: string
  approved_text: string | null
  researcher_comment: string | null
  reviewed_by: string | null
  reviewed_at: string | null
}

export type AxialUnassignedInput = {
  id: string
  concept_id: string
  source_code_ids: string[]
  reason: string
  evidence_links: Array<Record<string, unknown>>
  ai_status: string
  researcher_decision: string
  researcher_comment: string | null
  reviewed_by: string | null
  reviewed_at: string | null
}

export type Stage2InputPreview = {
  project_id: string
  stage_version_id: string
  stage1_version_id: string
  interview_id: string
  passage_count: number
  concept_count: number
  code_count: number
  codes: Array<{
    id: string
    code_text: string
    description: string | null
    concept_ids: string[]
    concept_source_keys: string[]
  }>
}

export type AxialProposal = {
  id: string
  project_id: string
  stage_version_id: string
  interview_id: string
  central_phenomenon: string
  ai_assessment: Record<string, unknown>
  ai_status: string
  source_concept_ids: string[]
  source_code_ids: string[]
  source_code_links: Array<{ concept_id: string; code_id: string }>
  evidence_links: Array<Record<string, unknown>>
  researcher_decision: string
  approved_central_phenomenon: string | null
  categories: AxialCategory[]
  unassigned_inputs: AxialUnassignedInput[]
  summary: {
    category_count: number
    subcategory_count: number
    property_count: number
    dimension_count: number
    pending_item_decisions: number
    pending_paradigm_decisions: number
    unassigned_count: number
    pending_unassigned_decisions: number
  }
}

export type ParadigmRepositoryItem = {
  category_id: string
  category_type: string
  repository_text: string
  proposal_id: string
  interview_id: string
  stage_version_id: string
  source_concept_ids: string[]
  evidence_links: Array<Record<string, unknown>>
  category_decision: string
  proposal_decision: string
  approved_central_phenomenon: string | null
}

export type CategoryDevelopmentItem = {
  id: string
  project_id: string
  stage_version_id: string
  item_type: 'category' | 'subcategory' | 'property' | 'dimension' | 'theme'
  parent_id: string | null
  name: string
  description: string | null
  abstraction_level: number
  source_concept_ids: string[]
  source_category_ids: string[]
  source_evidence: Array<Record<string, unknown>>
  ai_status: string
  researcher_decision: string
  approved_name: string | null
  approved_description: string | null
  reviewed_by: string | null
  researcher_comment: string | null
  reviewed_at: string | null
}

export type MergeProposal = {
  id: string
  project_id: string
  stage_version_id: string
  source_category_ids: string[]
  rationale: string
  supporting_evidence: Array<Record<string, unknown>>
  expected_result: string
  researcher_decision: string
  result_category_id: string | null
  reviewed_by: string | null
  researcher_comment: string | null
  reviewed_at: string | null
}

export type TheoreticalProposal = {
  id: string
  project_id: string
  source_phase4_version_id: string
  theoretical_model_version_id: string | null
  source_category_id?: string
  target_category_id?: string
  category_id?: string
  relationship_type?: string
  direction?: string
  rationale?: string
  supporting_evidence?: Array<Record<string, unknown>>
  contradicting_evidence?: Array<Record<string, unknown>>
  confidence?: number
  researcher_decision: string
}

export type TheoreticalModel = {
  id: string
  project_id: string
  stage_version_id: string
  source_phase4_version_id: string
  version_number: number
  status: 'draft' | 'under_review' | 'approved' | 'rejected' | 'stale'
  model_json: Record<string, unknown>
  mermaid_source: string | null
  coherence_assessment: Record<string, unknown>
  core_category_id: string | null
  approved_by: string | null
  approved_at: string | null
  rejected_by: string | null
  rejected_at: string | null
  relationships?: Array<Record<string, unknown>>
  coherence_findings?: Array<Record<string, unknown>>
}
