import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react'
import {
  DEVICE_TYPES,
  fetchDashboard,
  fetchDeviceAnalytics,
  registerDevice,
  type Device,
  type DeviceAnalytics,
  type DeviceDraft,
  type DeviceFilters,
  type DeviceStatus,
  type DeviceType,
  type DeviceSummary,
} from './api'
import './App.css'

const EMPTY_FORM: DeviceDraft = {
  device_id: '',
  name: '',
  device_type: 'router',
  ip_address: '',
}

const IPV4_PATTERN = /^(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)$/

function buildDeviceFilters(
  search: string,
  statusFilter: 'all' | DeviceStatus,
  deviceTypeFilter: 'all' | DeviceType,
): DeviceFilters {
  return {
    ...(search.trim() ? { search: search.trim() } : {}),
    ...(statusFilter !== 'all' ? { status: statusFilter } : {}),
    ...(deviceTypeFilter !== 'all' ? { device_type: deviceTypeFilter } : {}),
  }
}

function readableError(error: unknown) {
  if (error instanceof TypeError) {
    return 'Could not reach the NetPulse API. Check that the backend is running and try again.'
  }
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

function App() {
  const [devices, setDevices] = useState<Device[]>([])
  const [summary, setSummary] = useState<DeviceSummary | null>(null)
  const [analytics, setAnalytics] = useState<DeviceAnalytics | null>(null)
  const [analyticsDevices, setAnalyticsDevices] = useState<Device[]>([])
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | DeviceStatus>('all')
  const [deviceTypeFilter, setDeviceTypeFilter] = useState<'all' | DeviceType>('all')
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [analyticsLoading, setAnalyticsLoading] = useState(true)
  const [analyticsError, setAnalyticsError] = useState('')
  const [analyticsReload, setAnalyticsReload] = useState(0)
  const [formOpen, setFormOpen] = useState(false)
  const [form, setForm] = useState<DeviceDraft>(EMPTY_FORM)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState('')
  const [successMessage, setSuccessMessage] = useState('')
  const hasActiveFilters = Boolean(
    search.trim() || statusFilter !== 'all' || deviceTypeFilter !== 'all',
  )

  async function reloadDashboard() {
    setLoading(true)
    setLoadError('')
    try {
      const dashboard = await fetchDashboard(buildDeviceFilters(search, statusFilter, deviceTypeFilter))
      setDevices(dashboard.devices)
      setSummary(dashboard.summary)
    } catch (error) {
      setLoadError(readableError(error))
    } finally {
      setLoading(false)
    }
  }

  function refreshAnalytics() {
    setAnalyticsLoading(true)
    setAnalyticsError('')
    setAnalyticsReload((value) => value + 1)
  }

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    const timeout = window.setTimeout(async () => {
      setLoading(true)
      setLoadError('')
      try {
        const dashboard = await fetchDashboard(
          buildDeviceFilters(search, statusFilter, deviceTypeFilter),
          controller.signal,
        )
        if (active) {
          setDevices(dashboard.devices)
          setSummary(dashboard.summary)
        }
      } catch (error) {
        if (active && !controller.signal.aborted) setLoadError(readableError(error))
      } finally {
        if (active) setLoading(false)
      }
    }, search.trim() ? 250 : 0)

    return () => {
      active = false
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [search, statusFilter, deviceTypeFilter])

  useEffect(() => {
    let active = true
    const controller = new AbortController()

    void fetchDeviceAnalytics(controller.signal)
      .then((result) => {
        if (active) {
          setAnalytics(result.analytics)
          setAnalyticsDevices(result.devices)
        }
      })
      .catch((error: unknown) => {
        if (active && !controller.signal.aborted) setAnalyticsError(readableError(error))
      })
      .finally(() => {
        if (active) setAnalyticsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [analyticsReload])

  const statusByType = analyticsDevices.reduce<Partial<Record<DeviceType, { online: number; offline: number }>>>(
    (counts, device) => {
      const current = counts[device.device_type] ?? { online: 0, offline: 0 }
      current[device.status] += 1
      counts[device.device_type] = current
      return counts
    },
    {},
  )

  function clearFilters() {
    setSearch('')
    setStatusFilter('all')
    setDeviceTypeFilter('all')
  }

  function openForm() {
    setForm(EMPTY_FORM)
    setSubmitError('')
    setSuccessMessage('')
    setFormOpen(true)
  }

  function closeForm() {
    if (!submitting) setFormOpen(false)
  }

  function handleDialogKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === 'Escape') closeForm()
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSubmitError('')

    const normalized: DeviceDraft = {
      ...form,
      device_id: form.device_id.trim(),
      name: form.name.trim(),
      ip_address: form.ip_address.trim(),
    }

    if (!normalized.device_id || !normalized.name) {
      setSubmitError('Device ID and name are required.')
      return
    }
    if (!IPV4_PATTERN.test(normalized.ip_address)) {
      setSubmitError('Enter a valid IPv4 address, for example 192.168.1.10.')
      return
    }

    setSubmitting(true)
    try {
      const registered = await registerDevice(normalized)
      setFormOpen(false)
      setForm(EMPTY_FORM)
      setSuccessMessage(`${registered.name} was added to the inventory.`)
      await reloadDashboard()
      refreshAnalytics()
    } catch (error) {
      setSubmitError(readableError(error))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#overview" aria-label="NetPulse overview">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <span>netpulse<span className="brand-period">.</span></span>
        </a>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="primary-nav" aria-label="Main navigation">
          <a className="nav-item active" href="#overview"><span className="nav-glyph">/</span> Overview</a>
          <a className="nav-item" href="#inventory"><span className="nav-glyph">#</span> Devices</a>
        </nav>
        <div className="sidebar-bottom">
          <div className="connection-mark"><span className="live-dot" /> API connection</div>
          <span className="sidebar-version">NETPULSE / LOCAL</span>
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="breadcrumb"><span>Network operations</span><b>/</b> Overview</div>
          <div className="topbar-status"><span className="live-dot" /> LOCAL ENVIRONMENT</div>
        </header>

        <main id="overview" className="dashboard-main">
          <section className="page-heading">
            <div>
              <p className="eyebrow">NETWORK OPERATIONS <span>/</span> OVERVIEW</p>
              <h1>Device inventory</h1>
              <p className="page-intro">A clear view of the devices connected to your network.</p>
            </div>
            <button type="button" className="button button-primary add-button" onClick={openForm}>
              <span className="plus-mark" aria-hidden="true">+</span> Add Device
            </button>
          </section>

          {successMessage && (
            <div className="notice notice-success" role="status">
              <span className="notice-mark" aria-hidden="true">&#10003;</span>
              {successMessage}
              <button type="button" className="notice-dismiss" aria-label="Dismiss message" onClick={() => setSuccessMessage('')}>x</button>
            </div>
          )}

          {loadError && (
            <div className="notice notice-error" role="alert">
              <span>{loadError}</span>
              <button type="button" className="text-button" onClick={() => void reloadDashboard()}>Retry</button>
            </div>
          )}

          <section className="summary-grid" aria-label="Device summary">
            <div className="summary-item summary-total">
              <div className="summary-label"><span className="summary-index">01</span> TOTAL DEVICES</div>
              <div className="summary-number">{summary?.total_devices ?? (loading ? '--' : 0)}</div>
              <div className="summary-note">registered endpoints</div>
            </div>
            <div className="summary-item summary-online">
              <div className="summary-label"><span className="summary-index">02</span> ONLINE</div>
              <div className="summary-number">{summary?.online_count ?? (loading ? '--' : 0)}</div>
              <div className="summary-note"><span className="status-dot" /> responding normally</div>
            </div>
            <div className="summary-item summary-offline">
              <div className="summary-label"><span className="summary-index">03</span> OFFLINE</div>
              <div className="summary-number">{summary?.offline_count ?? (loading ? '--' : 0)}</div>
              <div className="summary-note"><span className="status-dot" /> requiring attention</div>
            </div>
          </section>

          <section id="inventory" className="inventory-section">
            <div className="section-heading">
              <div>
                <p className="eyebrow">FLEET</p>
                <h2>Registered devices</h2>
              </div>
              <div className="inventory-count">{loading ? 'Updating...' : `${devices.length} ${devices.length === 1 ? 'device' : 'devices'}`}</div>
            </div>

            <div className="inventory-toolbar">
              <label className="search-control">
                <span className="sr-only">Search devices</span>
                <input
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search name, IP, or device ID"
                  aria-label="Search devices by name, IP, or device ID"
                />
              </label>
              <label className="filter-control">
                <span>Status</span>
                <select
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value as typeof statusFilter)}
                  aria-label="Filter by status"
                >
                  <option value="all">All</option>
                  <option value="online">Online</option>
                  <option value="offline">Offline</option>
                </select>
              </label>
              <label className="filter-control">
                <span>Device type</span>
                <select
                  value={deviceTypeFilter}
                  onChange={(event) => setDeviceTypeFilter(event.target.value as typeof deviceTypeFilter)}
                  aria-label="Filter by device type"
                >
                  <option value="all">All</option>
                  {DEVICE_TYPES.map((type) => (
                    <option key={type} value={type}>{type[0].toUpperCase()}{type.slice(1)}</option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className="clear-filters"
                onClick={clearFilters}
                disabled={!hasActiveFilters}
              >
                Clear filters
              </button>
            </div>

            {loading && devices.length === 0 ? (
              <div className="table-message" role="status">Loading inventory...</div>
            ) : loadError ? (
              <div className="table-message" role="status">Inventory is unavailable until the API responds.</div>
            ) : devices.length === 0 ? (
              <div className="empty-state" role="status">
                <div className="empty-mark" aria-hidden="true"><span /><span /><span /></div>
                {hasActiveFilters ? (
                  <>
                    <h3>No devices match these filters</h3>
                    <p>Try a different search or clear your filters to see the full inventory.</p>
                    <button type="button" className="button button-quiet" onClick={clearFilters}>Clear filters</button>
                  </>
                ) : (
                  <>
                    <h3>No devices registered</h3>
                    <p>Add your first network device to start monitoring your inventory.</p>
                    <button type="button" className="button button-secondary" onClick={openForm}>Add your first device</button>
                  </>
                )}
              </div>
            ) : (
              <div className="table-wrap">
                <table className="device-table">
                  <thead>
                    <tr>
                      <th scope="col">DEVICE</th>
                      <th scope="col">TYPE</th>
                      <th scope="col">IP ADDRESS</th>
                      <th scope="col">STATUS</th>
                    </tr>
                  </thead>
                  <tbody>
                    {devices.map((device) => (
                      <tr key={device.device_id}>
                        <td data-label="DEVICE">
                          <div className="device-name">{device.name}</div>
                          <div className="device-id">{device.device_id}</div>
                        </td>
                        <td data-label="TYPE"><span className={`type-label type-${device.device_type}`}>{device.device_type}</span></td>
                        <td data-label="IP ADDRESS"><code className="ip-address">{device.ip_address}</code></td>
                        <td data-label="STATUS">
                          <span className={`status-pill status-${device.status}`}>
                            <span className="status-dot" />{device.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="analytics-section" aria-labelledby="analytics-title">
            <div className="section-heading analytics-section-heading">
              <div>
                <p className="eyebrow">NETWORK SIGNALS</p>
                <h2 id="analytics-title">Analytics</h2>
              </div>
              {analytics && <div className="inventory-count">{analytics.total_devices} devices · {analytics.total_alerts} alerts</div>}
            </div>

            {analyticsError ? (
              <div className="analytics-message analytics-error" role="alert">
                <span>{analyticsError}</span>
                <button type="button" className="text-button" onClick={refreshAnalytics}>Retry</button>
              </div>
            ) : analyticsLoading && !analytics ? (
              <div className="analytics-message" role="status">Loading analytics...</div>
            ) : analytics ? (
              <div className="analytics-grid">
                <section className="analytics-panel" aria-labelledby="device-analytics-title">
                  <div className="analytics-panel-heading">
                    <div>
                      <p className="eyebrow">FLEET HEALTH</p>
                      <h3 id="device-analytics-title">Device analytics</h3>
                    </div>
                    <div className="bar-legend" aria-label="Status legend">
                      <span><i className="legend-online" />Online</span>
                      <span><i className="legend-offline" />Offline</span>
                    </div>
                  </div>

                  {analytics.total_devices === 0 ? (
                    <div className="analytics-empty" role="status">No registered devices to break down.</div>
                  ) : (
                    <div className="type-bars">
                      {DEVICE_TYPES.map((type) => {
                        const counts = statusByType[type] ?? { online: 0, offline: 0 }
                        const total = counts.online + counts.offline
                        const onlineWidth = total ? (counts.online / total) * 100 : 0
                        const offlineWidth = total ? (counts.offline / total) * 100 : 0

                        return (
                          <div className="type-bar-row" key={type}>
                            <span className="type-bar-label">{type[0].toUpperCase()}{type.slice(1)}</span>
                            <div
                              className="stacked-bar"
                              role="img"
                              aria-label={`${type}: ${counts.online} online, ${counts.offline} offline`}
                            >
                              <span className="bar-online" style={{ width: `${onlineWidth}%` }} />
                              <span className="bar-offline" style={{ width: `${offlineWidth}%` }} />
                            </div>
                            <span className="type-bar-counts"><b>{counts.online}</b><i>/</i><b>{counts.offline}</b></span>
                          </div>
                        )
                      })}
                    </div>
                  )}
                </section>

                <section className="analytics-panel alert-analytics-panel" aria-labelledby="alert-analytics-title">
                  <div className="analytics-panel-heading">
                    <div>
                      <p className="eyebrow">EVENT ACTIVITY</p>
                      <h3 id="alert-analytics-title">Alert analytics</h3>
                    </div>
                  </div>
                  <div className="alert-metrics">
                    <div>
                      <span>Total alerts</span>
                      <strong>{analytics.total_alerts}</strong>
                    </div>
                    <div>
                      <span>Repeated-alert devices</span>
                      <strong>{analytics.repeated_alert_devices.length}</strong>
                    </div>
                  </div>

                  <div className="alert-subsection">
                    <h4>Repeated alerts</h4>
                    {analytics.repeated_alert_devices.length === 0 ? (
                      <div className="analytics-empty" role="status">No devices have repeated alerts.</div>
                    ) : (
                      <div className="table-wrap analytics-table-wrap">
                        <table className="device-table analytics-table">
                          <thead>
                            <tr><th scope="col">DEVICE ID</th><th scope="col">ALERTS</th></tr>
                          </thead>
                          <tbody>
                            {analytics.repeated_alert_devices.map((device) => (
                              <tr key={device.device_id}>
                                <td data-label="DEVICE ID"><code className="analytics-device-id">{device.device_id}</code></td>
                                <td data-label="ALERTS">{device.alert_count}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>

                  <div className="alert-subsection">
                    <h4>Latest alerts</h4>
                    {analytics.latest_alerts.length === 0 ? (
                      <div className="analytics-empty" role="status">No alerts recorded.</div>
                    ) : (
                      <ul className="latest-alert-list">
                        {analytics.latest_alerts.map((alert) => (
                          <li className="latest-alert" key={`${alert.device_id}-${alert.timestamp}`}>
                            <div className="latest-alert-meta">
                              <code className="analytics-device-id">{alert.device_id}</code>
                              <time dateTime={alert.timestamp}>{new Date(alert.timestamp).toLocaleString()}</time>
                            </div>
                            <p>{alert.message}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </section>
              </div>
            ) : null}
          </section>

          <footer className="page-footer">
            <span>NETPULSE DEVICE MONITOR</span>
            <span>{summary?.device_types.length ?? 0} DEVICE TYPES IN USE</span>
          </footer>
        </main>
      </div>

      {formOpen && (
        <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) closeForm() }}>
          <section className="registration-dialog" role="dialog" aria-modal="true" aria-labelledby="form-title" onKeyDown={handleDialogKeyDown}>
            <div className="dialog-heading">
              <div>
                <p className="eyebrow">DEVICE REGISTRATION</p>
                <h2 id="form-title">Add a device</h2>
                <p className="dialog-intro">Enter the device details to add it to your network inventory.</p>
              </div>
              <button type="button" className="close-button" aria-label="Close registration form" onClick={closeForm} disabled={submitting}>x</button>
            </div>

            {submitError && <div className="form-error" role="alert">{submitError}</div>}

            <form className="registration-form" onSubmit={(event) => void handleSubmit(event)}>
              <label className="form-field">
                <span>Device ID <b>Required</b></span>
                <input
                  autoFocus
                  autoComplete="off"
                  value={form.device_id}
                  onChange={(event) => setForm({ ...form, device_id: event.target.value })}
                  placeholder="e.g. router-01"
                  required
                />
              </label>
              <label className="form-field">
                <span>Device name <b>Required</b></span>
                <input
                  value={form.name}
                  onChange={(event) => setForm({ ...form, name: event.target.value })}
                  placeholder="e.g. Main router"
                  required
                />
              </label>
              <label className="form-field">
                <span>Device type <b>Required</b></span>
                <select
                  value={form.device_type}
                  onChange={(event) => setForm({ ...form, device_type: event.target.value as DeviceDraft['device_type'] })}
                  required
                >
                  {DEVICE_TYPES.map((type) => <option key={type} value={type}>{type[0].toUpperCase()}{type.slice(1)}</option>)}
                </select>
              </label>
              <label className="form-field">
                <span>IPv4 address <b>Required</b></span>
                <input
                  inputMode="decimal"
                  value={form.ip_address}
                  onChange={(event) => setForm({ ...form, ip_address: event.target.value })}
                  placeholder="192.168.1.10"
                  pattern={IPV4_PATTERN.source}
                  title="Enter a valid IPv4 address"
                  required
                />
              </label>
              <p className="form-hint">New devices are registered with an online status.</p>
              <div className="dialog-actions">
                <button type="button" className="button button-quiet" onClick={closeForm} disabled={submitting}>Cancel</button>
                <button type="submit" className="button button-primary" disabled={submitting}>
                  {submitting && <span className="spinner" aria-hidden="true" />}
                  {submitting ? 'Registering...' : 'Register device'}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
    </div>
  )
}

export default App