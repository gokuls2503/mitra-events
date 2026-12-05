import type { Item } from './api'

/** The quotation line carrying the lead's Garland list total (from the lead's Garland tab). */
export const GARLAND_LINE = 'Garland'

export const isGarlandLine = (i: Pick<Item, 'description'>) => i.description.trim().toLowerCase() === GARLAND_LINE.toLowerCase()

export function garlandLine(total: string | number, sac: string, taxRate: string): Item {
  return { description: GARLAND_LINE, sac, quantity: '1', unit: 'Nos', rate: String(Number(total)), discount: '0', tax_rate: taxRate }
}
