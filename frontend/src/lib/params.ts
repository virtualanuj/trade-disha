import type { ParamValues } from '../api/types'

/** one group of a section ("nse", "bias"), if the parameters have it */
export function paramGroup(
  params: ParamValues | undefined,
  section: string,
  group: string,
): Record<string, unknown> | undefined {
  const value = params?.[section]?.[group]
  return value && typeof value === 'object' ? (value as Record<string, unknown>) : undefined
}
