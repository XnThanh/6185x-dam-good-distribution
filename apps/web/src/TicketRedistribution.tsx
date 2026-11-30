import './TicketRedistribution.css'

type TicketRedistributionProps = {
  onNavigateToDegree: () => void;
};

export default function TicketRedistribution({
  onNavigateToDegree,
}: TicketRedistributionProps) {
  return (
    <main
      className="degree-application ticket-redistribution"
      data-node-id="7:174"
    >
      <div className="page-top-edge" />

      <header className="application-header">
        <div className="application-identity">
          <button
            className="atlas-mark-button"
            type="button"
            onClick={onNavigateToDegree}
            aria-label="Return to Degree Application"
          >
            <img
              className="atlas-mark"
              src="/assets/atlas-mark.svg"
              alt=""
            />
          </button>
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
          <article className="ticket-redistribution-card">
            <h2>How is ticket redistribution managed?</h2>
            <p>
              Every graduating student is guaranteed four guest tickets.
              Additional tickets are distributed based on student requests and
              availability. To ensure a fair distribution, the system
              prioritizes giving each student their first requested additional
              ticket before allocating second additional tickets, and so on. If
              multiple students are equally eligible for the remaining tickets,
              recipients are selected at random.
            </p>
            <p>
              Redistribution continues throughout the semester as students
              return tickets they no longer need. If additional tickets become
              available, they are automatically redistributed among students
              with outstanding requests. You can update your requested ticket
              amount at any time through Atlas, and the system will account for
              your updated request in subsequent distributions. Final
              allocations are confirmed on the Monday of commencement week.
            </p>
          </article>
        </div>
      </section>
    </main>
  );
}
