import { useState } from 'react'

type CommencementProps = {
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

export default function Commencement({ onNavigateToDashboard, onNavigateToDegree, onNavigateToTicketRedistribution }: CommencementProps) {
  const [hasTickets, setHasTickets] = useState(false)
  const [ticketCount, setTicketCount] = useState(4)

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
          {hasTickets ? (
            <>
              <p className="tickets-status tickets-status-allotted">{ticketCount} guest tickets</p>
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
            value={ticketCount}
            onChange={(event) => setTicketCount(Math.max(0, Number(event.target.value) || 0))}
          />
          <p className="tickets-current">Currently requested: {ticketCount} tickets</p>
          <p className="tickets-availability">Requests are subject to ticket availability.</p>
          <button
            type="button"
            className="commencement-save"
            onClick={() => setHasTickets(ticketCount > 0)}
          >
            Save changes
          </button>
        </div>
      </section>
    </main>
  )
}
