import { useState } from 'react'
import './DegreeApplication.css'

const steps = ['Degree Application', 'RSVP', 'Contact Info']
const terms = ['May 2027', 'August 2027', 'December 2027']
const requestUrl = '/api/v1/ceremonies/undergrad-2027/my-request'

type DegreeApplicationProps = {
  studentId: string
  onNavigateToTicketRedistribution: () => void
}

export default function DegreeApplication({ studentId, onNavigateToTicketRedistribution }: DegreeApplicationProps) {
  const activeStep = 'Degree Application'
  const [selectedTerm, setSelectedTerm] = useState('May 2027')
  const [isTermOpen, setIsTermOpen] = useState(false)
  const [ticketCount, setTicketCount] = useState(0)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [submissionMessage, setSubmissionMessage] = useState('')

  const submitApplication = async () => {
    setIsSubmitting(true)
    setSubmissionMessage('')

    try {
      const headers = { 'X-Dev-Student-Id': studentId }
      const currentRequest = await fetch(requestUrl, { headers })
      if (!currentRequest.ok) {
        throw new Error(`Could not load the current request (${currentRequest.status}): ${await currentRequest.text()}`)
      }

      const { version } = await currentRequest.json() as { version: number }
      const response = await fetch(requestUrl, {
        method: 'PUT',
        headers: { ...headers, 'Content-Type': 'application/json' },
        body: JSON.stringify({ requested: ticketCount, version }),
      })
      if (!response.ok) {
        throw new Error(`Could not submit the request (${response.status}): ${await response.text()}`)
      }

      setSubmissionMessage('Your ticket request has been submitted.')
    } catch (error) {
      setSubmissionMessage(error instanceof Error ? error.message : 'Could not submit your ticket request.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="degree-application" data-node-id="7:174">
      <div className="page-top-edge" />

      <header className="application-header">
        <div className="application-identity">
          <img className="atlas-mark" src="/assets/atlas-mark.svg" alt="" />
          <span className="application-title">Degree Application</span>
        </div>
        <span className="header-link help-link">Help</span>
        <span className="header-link contact-link">Contact Us</span>
        <div className="account-menu">
          <span>timbeaver</span>
          <img src="/assets/account-dropdown.svg" alt="" />
        </div>
      </header>

      <section className="application-content">
        <div className="application-workspace">
          <h1>Tim Beaver</h1>
          <div className="term-and-tabs">
            <div className={`graduation-date-selector ${isTermOpen ? 'open' : ''}`}>
              <span className="field-label">Graduation Date</span>
              <button
                className="term-dropdown"
                type="button"
                aria-expanded={isTermOpen}
                aria-haspopup="listbox"
                onClick={() => setIsTermOpen((open) => !open)}
              >
                <em>{selectedTerm || 'Select Term'}</em>
                <img src="/assets/term-chevron.svg" alt="" />
              </button>
              {isTermOpen && (
                <div className="term-options" role="listbox" aria-label="Graduation terms">
                  {terms.map((term) => (
                    <button
                      className="term-option"
                      key={term}
                      type="button"
                      role="option"
                      aria-selected={selectedTerm === term}
                      onClick={() => {
                        setSelectedTerm(term)
                        setIsTermOpen(false)
                      }}
                    >
                      {term}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <nav className="application-steps" aria-label="Application steps">
              {steps.map((step) => (
                <button
                  className={`application-step ${activeStep === step ? 'active' : ''}`}
                  key={step}
                  type="button"
                  disabled
                  aria-disabled="true"
                >
                  <span>{step}</span>
                  <span className="step-indicator" />
                </button>
              ))}
            </nav>
          </div>
          {selectedTerm ? (
            <>
              <div className="guest-ticket-request">
                <div className="guest-ticket-copy">
                  <p className="guest-ticket-question">
                    How many guest tickets do you request for the undergraduate ceremony?
                  </p>
                  <p className="guest-ticket-help">
                    See <button className="ticket-info-link" type="button" onClick={onNavigateToTicketRedistribution}>here</button> for a detailed explanation on how ticket redistribution is managed.
                  </p>
                </div>
                <div className="ticket-count-field">
                  <input
                    type="number"
                    min="0"
                    max="50"
                    value={ticketCount}
                    onChange={(event) => {
                      const nextCount = Number(event.target.value)
                      setTicketCount(Number.isFinite(nextCount) ? Math.min(50, Math.max(0, nextCount)) : 0)
                    }}
                    aria-label="Number of guest tickets"
                  />
                  <img src="/assets/number-controls.svg" alt="" />
                  <button
                    className="ticket-count-increase"
                    type="button"
                    aria-label="Increase ticket count"
                    onClick={() => setTicketCount((count) => Math.min(50, count + 1))}
                  />
                  <button
                    className="ticket-count-decrease"
                    type="button"
                    aria-label="Decrease ticket count"
                    onClick={() => setTicketCount((count) => Math.max(0, count - 1))}
                  />
                </div>
              </div>
              <div className="degree-application-submit">
                <button type="button" onClick={submitApplication} disabled={isSubmitting || !studentId}>
                  {isSubmitting ? 'Submitting...' : 'Submit Application'}
                </button>
                {!studentId && <p role="alert">Open this page from Atlas to load your student ID.</p>}
                {submissionMessage && (
                  <p role={submissionMessage.startsWith('Your ticket request') ? 'status' : 'alert'}>
                    {submissionMessage}
                  </p>
                )}
              </div>
            </>
          ) : (
            <div className="graduation-date-prompt">
              <p>Please select a graduation date.</p>
            </div>
          )}
        </div>
      </section>
    </main>
  )
}
