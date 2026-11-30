import './AtlasHome.css'

const navItems = [
  { label: 'Dashboard', icon: '/assets/home.svg' },
  { label: 'Degree Application', icon: '/assets/diploma.svg' },
  { label: 'Commencement', icon: '/assets/graduation.svg' },
  { label: 'Payments & Reimbursements', icon: '/assets/banknote.svg' },
  { label: 'Travel', icon: '/assets/plane.svg' },
  { label: 'Profile', icon: '/assets/user.svg' },
] as const

const shortcuts = [
  { label: 'Degree Application', icon: '/assets/diploma-icon.svg' },
  { label: 'Commencement', icon: '/assets/graduation-icon.svg' },
  { label: 'Payments & Reimbursements', icon: '/assets/banknote-icon.svg' },
  { label: 'Travel', icon: '/assets/plane-icon.svg' },
  { label: 'Profile', icon: '/assets/user-icon.svg' },
] as const

const atlasStudentId = '900000000'

type AtlasHomeProps = {
  onNavigateToDegree: (studentId: string) => void
  onNavigateToCommencement: (studentId: string) => void
}

export default function AtlasHome({ onNavigateToDegree, onNavigateToCommencement }: AtlasHomeProps) {
  return (
    <main className="atlas-page" data-node-id="3:75" data-name="Welcome dashboard">
      <aside className="atlas-sidebar" data-node-id="3:108" data-name="Sidebar">
        <div className="atlas-sidebar-name" data-node-id="3:109">Tim Beaver</div>
        <nav aria-label="Main navigation">
          {navItems.map((item) => (
            <button
              key={item.label}
              type="button"
              disabled={['Payments & Reimbursements', 'Travel', 'Profile'].includes(item.label)}
              className={`atlas-nav-item ${item.label === 'Dashboard' ? 'active' : ''}`}
              onClick={() => {
                if (item.label === 'Degree Application') onNavigateToDegree(atlasStudentId)
                if (item.label === 'Commencement') onNavigateToCommencement(atlasStudentId)
              }}
            >
              <img src={item.icon} alt="" aria-hidden="true" />
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
      </aside>

      <section className="atlas-content" data-node-id="3:126" data-name="Main content">
        <h1 data-node-id="3:76">Welcome Tim Beaver</h1>
        <div className="atlas-shortcuts">
          {shortcuts.map((shortcut) => (
            <button
              key={shortcut.label}
              type="button"
              disabled={['Payments & Reimbursements', 'Travel', 'Profile'].includes(shortcut.label)}
              onClick={() => {
                if (shortcut.label === 'Degree Application') onNavigateToDegree(atlasStudentId)
                if (shortcut.label === 'Commencement') onNavigateToCommencement(atlasStudentId)
              }}
            >
              <span className="atlas-shortcut-icon" aria-hidden="true">
                <img src={shortcut.icon} alt="" />
              </span>
              <span>{shortcut.label}</span>
            </button>
          ))}
        </div>
      </section>
    </main>
  )
}
