export const DEVICE_TYPES = ['router', 'switch', 'server'] as const

export type DeviceType = (typeof DEVICE_TYPES)[number]
export type DeviceStatus = 'online' | 'offline'

export type Device = {
  device_id: string
  name: string
  device_type: DeviceType
  ip_address: string
  status: DeviceStatus
}

export type DeviceDraft = Pick<Device, 'device_id' | 'name' | 'device_type' | 'ip_address'>

export type DeviceSummary = {
  total_devices: number
  online_count: number
  offline_count: number
  device_types: DeviceType[]
}

export type DeviceAnalytics = {
  total_devices: number
  online_devices: number
  offline_devices: number
  device_type_counts: { device_type: DeviceType; count: number }[]
  status_counts: { status: DeviceStatus; count: number }[]
  total_alerts: number
  alerts_per_device: { device_id: string; alert_count: number }[]
  repeated_alert_devices: { device_id: string; alert_count: number }[]
  latest_alerts: { device_id: string; message: string; timestamp: string }[]
}

export type DeviceFilters = {
  search?: string
  status?: DeviceStatus
  device_type?: DeviceType
}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'

function requestId() {
  return globalThis.crypto?.randomUUID?.() ?? `netpulse-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

function validationMessage(detail: unknown) {
  if (typeof detail === 'string') return detail
  if (!Array.isArray(detail)) return null

  return detail
    .map((item) => {
      if (!item || typeof item !== 'object') return String(item)
      const error = item as { loc?: unknown[]; msg?: string }
      const field = error.loc?.filter((part) => part !== 'body').at(-1)
      const label = typeof field === 'string' ? `${field.replaceAll('_', ' ')}: ` : ''
      return `${label}${error.msg ?? 'Invalid value'}`
    })
    .join(' ')
}

async function request<T>(
  path: string,
  options: { method?: 'GET' | 'POST'; body?: unknown; signal?: AbortSignal } = {},
) {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    method: options.method ?? 'GET',
    headers: {
      'X-Request-ID': requestId(),
      ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  })

  const result: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = result && typeof result === 'object' && 'detail' in result
      ? validationMessage(result.detail)
      : null
    throw new Error(detail || `Request failed (${response.status})`)
  }

  return result as T
}

export async function fetchDashboard(filters: DeviceFilters = {}, signal?: AbortSignal) {
  const query = new URLSearchParams()
  const search = filters.search?.trim()
  if (search) query.set('search', search)
  if (filters.status) query.set('status', filters.status)
  if (filters.device_type) query.set('device_type', filters.device_type)
  const queryString = query.size ? `?${query.toString()}` : ''

  const [devices, summary] = await Promise.all([
    request<Device[]>(`/devices${queryString}`, { signal }),
    request<DeviceSummary>('/devices/summary', { signal }),
  ])
  return { devices, summary }
}

export async function fetchDeviceAnalytics(signal?: AbortSignal) {
  const [analytics, devices] = await Promise.all([
    request<DeviceAnalytics>('/analytics/devices', { signal }),
    request<Device[]>('/devices', { signal }),
  ])
  return { analytics, devices }
}

export function registerDevice(device: DeviceDraft) {
  return request<Device>('/devices', { method: 'POST', body: device })
}