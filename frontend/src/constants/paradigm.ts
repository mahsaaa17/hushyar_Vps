export const PARADIGM_POSITIONS = {
  CAUSAL: 'شرایط علّی',
  CONTEXT: 'شرایط زمینه‌ای',
  INTERVENING: 'شرایط مداخله‌گر',
  STRATEGY: 'راهبردهای کنش و تعامل',
  CONSEQUENCE: 'پیامدها',
  CENTRAL: 'پدیده محوری',
} as const

export type ParadigmStandard = keyof typeof PARADIGM_POSITIONS

export function toParadigmStandard(value: unknown): ParadigmStandard | 'UNKNOWN' {
  if (typeof value !== 'string') return 'UNKNOWN'
  const direct = value.trim()
  if (direct in PARADIGM_POSITIONS) return direct as ParadigmStandard

  const aliases: Record<string, ParadigmStandard> = {
    causal_conditions: 'CAUSAL',
    'شرایط علی': 'CAUSAL',
    'شرایط علّی': 'CAUSAL',
    context: 'CONTEXT',
    'contextual conditions': 'CONTEXT',
    'شرایط زمینه‌ای': 'CONTEXT',
    intervening_conditions: 'INTERVENING',
    'شرایط مداخله‌گر': 'INTERVENING',
    action_interaction: 'STRATEGY',
    'راهبردهای کنش و تعامل': 'STRATEGY',
    'راهبردهای کنش/تعامل': 'STRATEGY',
    consequences: 'CONSEQUENCE',
    'پیامدها': 'CONSEQUENCE',
    'پیامد': 'CONSEQUENCE',
    central: 'CENTRAL',
    'پدیده محوری': 'CENTRAL',
  }
  return aliases[direct.trim().toLowerCase()] ||
    aliases[direct.trim()] ||
    'UNKNOWN'
}

export function toParadigmPersian(value: unknown): string {
  const standard = toParadigmStandard(value)
  return standard === 'UNKNOWN'
    ? 'نامشخص'
    : PARADIGM_POSITIONS[standard]
}
