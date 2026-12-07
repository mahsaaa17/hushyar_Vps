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
  review_id: string
  concept_id: string
  ai_assessment: Record<string, unknown>
  ai_status: string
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
    evidence_text: string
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

export type AxialCategory = {
  category_id: string
  category_type: string
  proposed_text: string
  source_concept_ids: string[]
  evidence_links: Array<Record<string, unknown>>
  ai_assessment: Record<string, unknown>
  ai_status: string
  researcher_decision: string
  approved_text: string | null
  researcher_comment: string | null
  reviewed_by: string | null
  reviewed_at: string | null
}

export type AxialProposal = {
  id: string
  project_id: string
  stage_version_id: string
  interview_id: string
  central_phenomenon: string
  ai_assessment: Record<string, unknown>
  ai_status: string
  researcher_decision: string
  approved_central_phenomenon: string | null
  categories: AxialCategory[]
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
