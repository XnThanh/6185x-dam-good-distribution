import { useEffect, useState } from 'react'
import './Commencement.css'

const requestUrl = '/api/v1/ceremonies/undergrad-2027/my-request'
const ticketsUrl = '/api/v1/ceremonies/undergrad-2027/my-tickets/qr-codes'
const userUrl = '/api/v1/me'
const baselineTickets = 4
const ticketPrice = 15

type TicketRequest = {
  requested: number
  assigned: number
  version: number
  status: 'released' | 'confirmed' | 'partial' | 'pending'
}

type AtlasUser = {
  arm_eligible: boolean
}

type CurrentTicketRequest = TicketRequest & {
  qr_codes_available: boolean
  qr_codes_available_on: string
}

type GuestTicket = {
  number: number
  qr_code: string
}

async function fetchGuestTickets(studentId: string): Promise<GuestTicket[]> {
  const response = await fetch(ticketsUrl, {
    headers: { 'X-Dev-Student-Id': studentId },
  })
  if (!response.ok) {
    throw new Error(`Could not load guest ticket QR codes (${response.status}): ${await response.text()}`)
  }
  const data = await response.json() as { tickets: GuestTicket[] }
  return data.tickets
}

function formatQrReleaseDate(date: string): string {
  const [year, month, day] = date.split('-').map(Number)
  return new Intl.DateTimeFormat('en-US', {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(year, month - 1, day)))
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
  const [requestStatus, setRequestStatus] = useState<TicketRequest['status'] | null>(null)
  const [armEligible, setArmEligible] = useState<boolean | null>(null)
  const [isRequestLoaded, setIsRequestLoaded] = useState(false)
  const [guestTickets, setGuestTickets] = useState<GuestTicket[]>([])
  const [isLoadingTickets, setIsLoadingTickets] = useState(true)
  const [qrCodesAvailable, setQrCodesAvailable] = useState(false)
  const [qrCodesAvailableOn, setQrCodesAvailableOn] = useState('2027-05-24')
  const [version, setVersion] = useState<number | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [requestError, setRequestError] = useState('')
  const [saveMessage, setSaveMessage] = useState('')

  useEffect(() => {
    let isCurrent = true

    const loadRequest = async () => {
      setIsLoading(true)
      setIsLoadingTickets(true)
      setGuestTickets([])
      setAssignedCount(0)
      setTicketCount(null)
      setCurrentRequested(null)
      setVersion(null)
      setRequestStatus(null)
      setQrCodesAvailable(false)
      setArmEligible(null)
      setIsRequestLoaded(false)
      setRequestError('')

      if (!studentId) {
        setRequestError('Open this page from Atlas to load your student ID.')
        setIsLoading(false)
        setIsLoadingTickets(false)
        return
      }

      try {
        const headers = { 'X-Dev-Student-Id': studentId }
        const [requestResponse, userResponse] = await Promise.all([
          fetch(requestUrl, { headers }),
          fetch(userUrl, { headers }),
        ])
        if (!requestResponse.ok) {
          throw new Error(`Could not load the current request (${requestResponse.status}): ${await requestResponse.text()}`)
        }
        if (!userResponse.ok) {
          throw new Error(`Could not load your Atlas profile (${userResponse.status}): ${await userResponse.text()}`)
        }
        const [request, user] = await Promise.all([
          requestResponse.json() as Promise<CurrentTicketRequest>,
          userResponse.json() as Promise<AtlasUser>,
        ])
        if (isCurrent) {
          setTicketCount(request.requested)
          setCurrentRequested(request.requested)
          setAssignedCount(request.assigned)
          setVersion(request.version)
          setRequestStatus(request.status)
          setQrCodesAvailable(request.qr_codes_available)
          setQrCodesAvailableOn(request.qr_codes_available_on)
          setArmEligible(user.arm_eligible)
          setIsRequestLoaded(true)
        }

        if (request.qr_codes_available && request.assigned > 0) {
          const tickets = await fetchGuestTickets(studentId)
          if (isCurrent) setGuestTickets(tickets)
        }
      } catch (error) {
        if (isCurrent) {
          setRequestError(error instanceof Error ? error.message : 'Could not load commencement tickets.')
        }
      } finally {
        if (isCurrent) {
          setIsLoading(false)
          setIsLoadingTickets(false)
        }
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
      setRequestStatus(request.status)
      setSaveMessage('Your ticket request has been saved.')
      if (qrCodesAvailable && request.assigned > 0) {
        setIsLoadingTickets(true)
        try {
          setGuestTickets(await fetchGuestTickets(studentId))
        } catch (error) {
          setRequestError(error instanceof Error
            ? `Your request was saved, but ${error.message}`
            : 'Your request was saved, but your QR codes could not be refreshed.')
        } finally {
          setIsLoadingTickets(false)
        }
      } else {
        setGuestTickets([])
      }
    } catch (error) {
      setRequestError(error instanceof Error ? error.message : 'Could not save the request.')
    } finally {
      setIsSaving(false)
    }
  }

  const hasUnsavedChanges = ticketCount !== null
    && currentRequested !== null
    && ticketCount !== currentRequested
  const extraTickets = Math.max(0, assignedCount - baselineTickets)
  const donatedTickets = Math.max(0, baselineTickets - assignedCount)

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
              {qrCodesAvailable ? (
                <>
                  <h3 className="guest-ticket-heading">Guest ticket QR codes</h3>
                  {isLoadingTickets ? (
                    <p className="tickets-description">Loading your QR codes...</p>
                  ) : (
                    <div className="guest-ticket-codes">
                      {guestTickets.map((ticket) => (
                        <figure className="guest-ticket-code" key={ticket.number}>
                          <img src={ticket.qr_code} alt={`QR code for guest ticket ${ticket.number}`} />
                          <figcaption>Guest ticket {ticket.number}</figcaption>
                        </figure>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <p className="tickets-description">
                  QR codes will be available on {formatQrReleaseDate(qrCodesAvailableOn)}.
                </p>
              )}
            </>
          ) : (
            <>
              <p className="tickets-status">Not yet allotted</p>
              <p className="tickets-description">Your allotted guest tickets will appear here once confirmed.</p>
            </>
          )}
          {isRequestLoaded && assignedCount > baselineTickets && (
            <p className="tickets-cost-status" role="status">
              {armEligible
                ? `ARM Coalition member: no payment is due for your ${extraTickets} additional guest ticket${extraTickets === 1 ? '' : 's'}.`
                : `You received ${extraTickets} additional guest ticket${extraTickets === 1 ? '' : 's'}. Amount due: $${extraTickets * ticketPrice} ($${ticketPrice} per ticket).`}
            </p>
          )}
          {isRequestLoaded && requestStatus === 'released' && assignedCount < baselineTickets && (
            <p className="tickets-cost-status" role="status">
              {`You donated ${donatedTickets} of your ${baselineTickets} included guest tickets. You will receive $${donatedTickets * ticketPrice} ($${ticketPrice} per donated ticket).`}
            </p>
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
