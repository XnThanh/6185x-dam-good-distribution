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

  if (page === 'atlas') {
    return (
      <AtlasHome
        onNavigateToDegree={() => navigateTo('degree')}
        onNavigateToCommencement={() => navigateTo('commencement')}
      />
    )
  }
  if (page === 'degree') {
    return (
      <DegreeApplication
        onNavigateToTicketRedistribution={() => navigateTo('tickets')}
      />
    )
  }
  if (page === 'tickets') {
    return (
      <TicketRedistribution
        onNavigateToDegree={() => navigateTo('degree')}
      />
    )
  }
  return (
    <Commencement
      onNavigateToDashboard={() => navigateTo('atlas')}
      onNavigateToDegree={() => navigateTo('degree')}
      onNavigateToTicketRedistribution={() => navigateTo('tickets')}
    />
  )
}
