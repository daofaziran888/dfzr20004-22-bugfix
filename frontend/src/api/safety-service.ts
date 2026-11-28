import { request } from './client'

/** 航线安全状态（可指定过航时刻）。 */
export async function fetchRouteSafety(routeId: number, moment: string) {
  const query = new URLSearchParams({ moment }).toString()
  const response = await request(`/api/pipeline/route/${routeId}/safety?${query}`)
  if (!response.ok) throw new Error('航线安全状态查询失败')
  return response.json()
}

/** 按指定过航时刻出具航线安全原因单（安全回执）。 */
export async function issueSafetyReceipt(routeId: number, moment: string, voyageId?: number) {
  const params = new URLSearchParams({ moment })
  if (voyageId) params.set('voyage_id', String(voyageId))
  const response = await request(
    `/api/pipeline/route/${routeId}/safety-receipt?${params.toString()}`,
    { method: 'POST' },
  )
  if (!response.ok) throw new Error('安全原因单出具失败')
  return response.json()
}

/** 已到期禁令历史回查。 */
export async function fetchBanHistory(routeId: number, moment: string) {
  const query = new URLSearchParams({ moment }).toString()
  const response = await request(`/api/pipeline/route/${routeId}/ban-history?${query}`)
  if (!response.ok) throw new Error('禁令历史查询失败')
  return response.json()
}

/** 航次发船核验。 */
export async function fetchDepartureCheck(voyageId: number) {
  const response = await request(`/api/pipeline/voyage/${voyageId}/departure-check`)
  if (!response.ok) throw new Error('发船核验查询失败')
  return response.json()
}

/** 航次受禁令影响改期并释放原出发时段。 */
export async function adjustVoyageForBan(voyageId: number, newDeparture: string, slotName: string) {
  const params = new URLSearchParams({ new_departure: newDeparture, slot_name: slotName })
  const response = await request(
    `/api/pipeline/voyage/${voyageId}/adjust-for-ban?${params.toString()}`,
    { method: 'POST' },
  )
  if (!response.ok) throw new Error('航次调整失败')
  return response.json()
}

/** 登记出发时段（被占用时自动候补）。 */
export async function registerSlot(params: {
  slot_name: string
  departure_time: string
  applicant_ship: string
  voyage_id?: number
}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, value]) => value !== undefined && value !== '') as [string, string][],
  ).toString()
  const response = await request(`/api/pipeline/slots/register?${query}`, { method: 'POST' })
  if (!response.ok) throw new Error('出发时段登记失败')
  return response.json()
}

/** 查询出发时段占用与候补情况。 */
export async function fetchSlotOccupancy(slotName: string) {
  const response = await request(`/api/pipeline/slots/${encodeURIComponent(slotName)}/occupancy`)
  if (!response.ok) throw new Error('出发时段占用查询失败')
  return response.json()
}
