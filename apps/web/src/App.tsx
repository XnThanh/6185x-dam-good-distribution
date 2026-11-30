import { useEffect, useState } from 'react'
import AtlasHome from './AtlasHome'
import DegreeApplication from './DegreeApplication'
import Commencement from './Commencement'
import TicketRedistribution from './TicketRedistribution'

export default function App() {
  const getPage = () => {
    if (window.location.pathname === '/degree-application') return 'degree'
    if (window.location.pathname === '/commencement') return 'commencement'
    if (window.location.pathname === '/ticket-redistribution') return 'tickets'
    return 'atlas'
  }
  const [page, setPage] = useState<'atlas' | 'degree' | 'commencement' | 'tickets'>(getPage())
  const [studentId, setStudentId] = useState('')

  useEffect(() => {
    const handlePopState = () => {
      setPage(getPage())
    }

    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  const navigateTo = (destination: 'atlas' | 'degree' | 'commencement' | 'tickets') => {
    const path = destination === 'degree'
      ? '/degree-application'
      : destination === 'commencement'
        ? '/commencement'
        : destination === 'tickets'
          ? '/ticket-redistribution'
        : '/'
    window.history.pushState({}, '', path)
    setPage(destination)
  }

  const navigateToDegree = (atlasStudentId = studentId) => {
    if (atlasStudentId) setStudentId(atlasStudentId)
    navigateTo('degree')
  }

  const navigateToCommencement = (atlasStudentId = studentId) => {
    if (atlasStudentId) setStudentId(atlasStudentId)
    navigateTo('commencement')
  }

  if (page === 'atlas') {
    return (
      <AtlasHome
        onNavigateToDegree={navigateToDegree}
        onNavigateToCommencement={navigateToCommencement}
      />
    )
  }
  if (page === 'degree') {
    return (
      <DegreeApplication
        studentId={studentId}
        onNavigateToTicketRedistribution={() => navigateTo('tickets')}
      />
    )
  }
  if (page === 'tickets') {
    return (
      <TicketRedistribution
        onNavigateToDegree={() => navigateToDegree()}
      />
    )
  }
  return (
    <Commencement
      studentId={studentId}
      onNavigateToDashboard={() => navigateTo('atlas')}
      onNavigateToDegree={() => navigateToDegree()}
      onNavigateToTicketRedistribution={() => navigateTo('tickets')}
    />
  )
}
