const NAV_ICONS = {
  overview: <><path d="M12 2L3 7l2 6V12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2v-2l2-6-9-7z" /></>,
  workspaces: <><path d="M3 5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5zM16 17H4v-2h12v2zM16 13H4v-2h12v2zM16 9H4V7h12v2z" /></>,
  employees: <><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M23 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13A4 4 0 0 1 20.5 7V13" /></>,
  organization: <><path d="M3 3v18h18V3H3zM5 9a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V9z" /></>,
  memory: <><path d="M4 5h7l2 2h7v14H4V5z" /><path d="M4 10h16M8 14h8m-8 3h5" /></>,
  audit: <><path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z" /><path d="m8 12 3 3 5-6" /></>,
  daily: <><path d="M3 9h18M9 9v12m4-8h4m-4 4h4" /></>,
  assistant: <><path d="m12 3 2.6 6.4L21 12l-6.4 2.6L12 21l-2.6-6.4L3 12l6.4-2.6L12 3Z" /><path d="M20 2v4m-2-2h4" /></>,
  work: <><path d="m5 12 4 4L19 6" /></>,
  home: <><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /><polyline points="9 22 9 12 15 12 15 22" /></>,
}

export function NavIcon({ name, className = '' }: { name: keyof typeof NAV_ICONS; className?: string }) {
  return <svg className={`af-nav-icon ${className}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{NAV_ICONS[name]}</svg>
}
