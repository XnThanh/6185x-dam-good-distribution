import { useEffect, useState } from 'react'

const requestUrl = '/api/v1/ceremonies/undergrad-2027/my-request'

type TicketRequest = {
  requested: number
  assigned: number
  version: number
}

type CommencementProps = {
  studentId: string
  onNavigateToDashboard: () => void
  onNavigateToDegree: () => void
  onNavigateToTicketRedistribution: () => void
}

const navItems = [
  { label: 'Dashboard', icon: '/assets/home.svg' },
  { label: 'Degree Application', icon: '/assets/diploma.svg' },
  { label: 'Commencement', icon: '/assets/graduation.svg' },
  { label: 'Payments & Reimbursements', icon: '/assets/banknote.svg' },
  { label: 'Travel', icon: '/assets/plane.svg' },
  { label: 'Profile', icon: '/assets/user.svg' },
] as const

export default function Commencement({
  studentId,
  onNavigateToDashboard,
  onNavigateToDegree,
  onNavigateToTicketRedistribution,
}: CommencementProps) {
  const [ticketCount, setTicketCount] = useState<number | null>(null)
  const [currentRequested, setCurrentRequested] = useState<number | null>(null)
  const [assignedCount, setAssignedCount] = useState(0)
  const [version, setVersion] = useState<number | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [requestError, setRequestError] = useState('')
  const [saveMessage, setSaveMessage] = useState('')

  useEffect(() => {
    let isCurrent = true

    const loadRequest = async () => {
      setIsLoading(true)
      setRequestError('')

      if (!studentId) {
        setRequestError('Open this page from Atlas to load your student ID.')
        setIsLoading(false)
        return
      }

      try {
        const response = await fetch(requestUrl, {
          headers: { 'X-Dev-Student-Id': studentId },
        })
        if (!response.ok) {
          throw new Error(`Could not load the current request (${response.status}): ${await response.text()}`)
        }

        const request = await response.json() as TicketRequest
        if (isCurrent) {
          setTicketCount(request.requested)
          setCurrentRequested(request.requested)
          setAssignedCount(request.assigned)
          setVersion(request.version)
        }
      } catch (error) {
        if (isCurrent) {
          setRequestError(error instanceof Error ? error.message : 'Could not load the current request.')
        }
      } finally {
        if (isCurrent) setIsLoading(false)
      }
    }

    void loadRequest()
    return () => {
      isCurrent = false
    }
  }, [studentId])

  const saveRequest = async () => {
    if (!studentId || ticketCount === null || version === null) return

    setIsSaving(true)
    setRequestError('')
    setSaveMessage('')

    try {
      const response = await fetch(requestUrl, {
        method: 'PUT',
        headers: {
          'X-Dev-Student-Id': studentId,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ requested: ticketCount, version }),
      })
      if (!response.ok) {
        throw new Error(`Could not save the request (${response.status}): ${await response.text()}`)
      }

      const request = await response.json() as TicketRequest
      setTicketCount(request.requested)
      setCurrentRequested(request.requested)
      setAssignedCount(request.assigned)
      setVersion(request.version)
      setSaveMessage('Your ticket request has been saved.')
    } catch (error) {
      setRequestError(error instanceof Error ? error.message : 'Could not save the request.')
    } finally {
      setIsSaving(false)
    }
  }

  const hasUnsavedChanges = ticketCount !== null
    && currentRequested !== null
    && ticketCount !== currentRequested

  return (
    <main className="commencement-page">
      <aside className="atlas-sidebar">
        <div className="atlas-sidebar-name">Tim Beaver</div>
        <nav aria-label="Main navigation">
          {navItems.map((item) => (
            <button
              key={item.label}
              type="button"
              disabled={['Payments & Reimbursements', 'Travel', 'Profile'].includes(item.label)}
              className={`atlas-nav-item ${item.label === 'Commencement' ? 'active' : ''}`}
              onClick={() => {
                if (item.label === 'Dashboard') onNavigateToDashboard()
                if (item.label === 'Degree Application') onNavigateToDegree()
              }}
            >
              <img src={item.icon} alt="" aria-hidden="true" />
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
      </aside>

      <section className="commencement-content">
        <h1>Commencement</h1>
        <button className="commencement-term" type="button" aria-label="Graduation date">
          May 2027
        </button>

        <div className="commencement-allocation-card">
          <h2>Tickets allotted</h2>
          {assignedCount > 0 ? (
            <>
              <p className="tickets-status tickets-status-allotted">{assignedCount} guest tickets</p>
              <p className="tickets-description">Your allotted guest tickets have been confirmed.</p>
            </>
          ) : (
            <>
              <p className="tickets-status">Not yet allotted</p>
              <p className="tickets-description">Your allotted guest tickets will appear here once confirmed.</p>
            </>
          )}
        </div>

        <div className="commencement-update-card">
          <h2>Update tickets</h2>
          <p className="tickets-update-description">
            Update the number of guest tickets you would like to request.<br />
            See <button className="ticket-info-link" type="button" onClick={onNavigateToTicketRedistribution}>here</button> for a detailed explanation on how ticket redistribution is managed.
          </p>
          <label htmlFor="guest-tickets">Guest tickets requested</label>
          <input
            id="guest-tickets"
            type="number"
            min="0"
            max="50"
            value={ticketCount ?? ''}
            disabled={isLoading || isSaving || ticketCount === null}
            onChange={(event) => {
              const nextCount = Number(event.target.value)
              setTicketCount(Number.isFinite(nextCount) ? Math.min(50, Math.max(0, nextCount)) : 0)
            }}
          />
          <p className="tickets-current">
            {isLoading
              ? 'Loading current request...'
              : currentRequested === null
                ? 'Current request unavailable.'
                : `Currently requested: ${currentRequested} tickets`}
          </p>
          <p className="tickets-availability">Requests are subject to ticket availability.</p>
          {requestError && <p role="alert">{requestError}</p>}
          {saveMessage && <p role="status">{saveMessage}</p>}
          <button
            type="button"
            className={`commencement-save ${hasUnsavedChanges ? 'is-dirty' : ''}`}
            onClick={saveRequest}
            disabled={isLoading || isSaving || !hasUnsavedChanges || version === null}
          >
            {isSaving ? 'Saving...' : 'Save changes'}
          </button>
        </div>
      </section>
    </main>
  )
}
