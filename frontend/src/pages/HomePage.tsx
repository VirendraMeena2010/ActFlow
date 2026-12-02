import { useEffect, useRef, useState } from 'react'
import { Link, Navigate } from 'react-router-dom'
import { useAuth } from '../state/authContext'

import './landing.css'

// Future video location: set the published YouTube privacy-enhanced embed URL here.
// Keep empty until available. The player only loads after a visitor chooses to watch.
const PRODUCT_DEMO_YOUTUBE_EMBED_URL: string = ''
const COPYRIGHT_YEAR = new Date().getFullYear()

const workflow = [
  { title: 'Bring your context', copy: 'Connect your workspace and the business knowledge that matters.' },
  { title: 'Find the signal', copy: 'ActFlow brings your work, priorities and commitments into context.' },
  { title: 'Think it through', copy: 'Ask questions, prepare for meetings and get a clearer next step.' },
  { title: 'Stay in control', copy: 'Review the exact details and approve consequential actions.' },
  { title: 'Keep moving', copy: 'Keep tasks organized and commitments visible as work moves forward.' },
]

function BrandMark({ className = '' }: { className?: string }) {
  return <svg className={`lp-brand-mark ${className}`} viewBox="0 0 32 32" fill="currentColor" aria-hidden="true" focusable="false"><path d="M3 26 15 5h7L10 26H3Zm16-11 7 11h-8l-3-5 4-6Z" /></svg>
}

function Icon({ name, className = '' }: { name: 'arrow' | 'play' | 'spark' | 'calendar' | 'memory' | 'daily' | 'mail' | 'shield' | 'check' | 'menu' | 'close' | 'commitment'; className?: string }) {
  const paths = {
    arrow: <path d="M5 12h14m-6-6 6 6-6 6" />,
    play: <path d="m9 5 11 7-11 7V5Z" />,
    spark: <><path d="m12 3 2.6 6.4L21 12l-6.4 2.6L12 21l-2.6-6.4L3 12l6.4-2.6L12 3Z" /><path d="M20 2v4m-2-2h4" /></>,
    calendar: <><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M7 3v4m10-4v4M3 11h18m-13 4h2m4 0h2" /></>,
    memory: <><path d="M4 5h7l2 2h7v14H4V5Z" /><path d="M4 10h16M8 14h8m-8 3h5" /></>,
    daily: <><rect x="3" y="3" width="18" height="18" rx="2" /><path d="M3 9h18M9 9v12m4-8h4m-4 4h4" /></>,
    mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 6 9 7 9-7" /></>,
    shield: <><path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z" /><path d="m8 12 3 3 5-6" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    menu: <path d="M4 7h16M4 12h16M4 17h16" />,
    close: <path d="m6 6 12 12M6 18 18 6" />,
    commitment: <><path d="m12 3 8 5v9l-8 4-8-4V8l8-5Z" /><path d="m8 12 3 3 5-6" /></>,
  }
  return <svg className={`lp-icon ${className}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{paths[name]}</svg>
}

function WorkspacePreview() {
  const [view, setView] = useState<'daily' | 'assistant'>('daily')
  const isDaily = view === 'daily'

  return (
    <figure className="lp-product" id="product" aria-labelledby="product-caption">
      <div className="lp-preview-window">
        <div className="lp-preview-topbar">
          <div className="lp-window-dots" aria-hidden="true"><i /><i /><i /></div>
          <span>One workspace. A clearer way forward.</span>
          <span className="lp-preview-badge">Product preview</span>
        </div>
        <div className="lp-preview-grid">
          <div className="lp-preview-sidebar">
            <div className="lp-preview-brand"><BrandMark /> ActFlow</div>
            <p className="lp-preview-nav-label">YOUR WORKSPACE</p>
            <div className="lp-preview-switch" role="group" aria-label="Choose a product preview">
              <button type="button" aria-pressed={isDaily} onClick={() => setView('daily')}><Icon name="daily" />Daily Workspace</button>
              <button type="button" aria-pressed={!isDaily} onClick={() => setView('assistant')}><Icon name="spark" />General Assistant</button>
            </div>
            <div className="lp-preview-secondary" aria-hidden="true">
              <span><Icon name="commitment" />Tasks &amp; commitments</span>
              <span><Icon name="memory" />Business memory</span>
              <div className="lp-preview-sidebar-note"><span className="lp-context-dot" />Shared context.<br />Separate conversations.</div>
            </div>
            <div className="lp-preview-profile"><span>AM</span><div>Alex Morgan<small>Illustrative workspace</small></div></div>
          </div>
          <div className="lp-preview-conversation" aria-live="polite" aria-atomic="true">
            <div className="lp-preview-page-label"><Icon name={isDaily ? 'daily' : 'spark'} />{isDaily ? 'Daily Workspace' : 'General Assistant'}<span>EXAMPLE</span></div>
            <p className="lp-preview-greeting">{isDaily ? 'Good morning, Alex.' : 'Space for the bigger picture.'}</p>
            <p className="lp-preview-subtitle">{isDaily ? "Let's make room for what matters today." : 'Your business context, beyond the day-to-day.'}</p>
            <div className="lp-preview-user-message"><span className="lp-avatar">AM</span><p>{isDaily ? 'What needs my attention today?' : 'How should we approach our next launch?'}</p></div>
            <div className="lp-preview-assistant-message">
              <span className="lp-assistant-avatar"><BrandMark /></span>
              <div>
                <p className="lp-preview-author">ActFlow <span>IN CONTEXT</span></p>
                <p>{isDaily ? 'Your launch review is at 10:30. Here are the three things worth focusing on first.' : 'Your launch plan puts a focused release ahead of a broad rollout. Start with the decisions that unblock the team.'}</p>
                <ol className="lp-preview-priorities">
                  <li><span>01</span><div><strong>{isDaily ? 'Make the launch decision' : 'Define a focused first release'}</strong><small>{isDaily ? 'Review the open questions before your meeting.' : 'Use the launch goals to set clear boundaries.'}</small></div><span className="lp-priority-tag">{isDaily ? 'First up' : 'Focus'}</span></li>
                  <li><span>02</span><div><strong>{isDaily ? 'Unblock the proposal' : 'Surface the open decisions'}</strong><small>{isDaily ? 'The team is waiting on your feedback.' : 'Bring the trade-offs into the conversation.'}</small></div></li>
                  <li><span>03</span><div><strong>{isDaily ? 'Close the loop with Maya' : 'Turn the plan into next steps'}</strong><small>{isDaily ? 'A follow-up draft is ready for your review.' : 'Keep actionable tasks and promises distinct.'}</small></div></li>
                </ol>
                <div className="lp-preview-sources"><span>Context</span><span><Icon name="memory" />Launch plan</span><span><Icon name={isDaily ? 'calendar' : 'memory'} />{isDaily ? 'Calendar' : 'Team notes'}</span></div>
              </div>
            </div>
            <div className="lp-preview-proposal"><Icon name="shield" /><div><strong>{isDaily ? 'A draft. Not a sent email.' : 'A recommendation. Not an executed action.'}</strong><span>You review the details. You decide what happens.</span></div><a href="#controlled-actions" aria-label="Learn how controlled AI actions work"><Icon name="arrow" /></a></div>
          </div>
          <aside className="lp-preview-agenda" aria-label={isDaily ? 'Illustrative meetings and commitments' : 'Illustrative business memory'}>
            <div>
              <p className="lp-preview-aside-label">{isDaily ? 'ON YOUR CALENDAR' : 'BUSINESS MEMORY'}</p>
              <div className="lp-preview-meeting"><span className="lp-meeting-icon"><Icon name={isDaily ? 'calendar' : 'memory'} /></span><p>{isDaily ? 'Launch review' : 'Launch principles'}</p><small>{isDaily ? '10:30 - 11:00 / Product team' : 'Business knowledge / Launch plan'}</small><div className="lp-meeting-divider" /><span className="lp-preview-small-label">{isDaily ? 'WALK IN PREPARED' : 'RELEVANT CONTEXT'}</span><p className="lp-meeting-note">{isDaily ? 'Align on scope, resolve open questions, agree on the next step.' : 'A focused release. Clear ownership. A deliberate next step.'}</p></div>
            </div>
            <div className="lp-preview-commitment"><p className="lp-preview-aside-label">{isDaily ? 'A COMMITMENT TO KEEP' : 'YOUR CONTEXT, CONNECTED'}</p><Icon name="commitment" /><p>{isDaily ? 'Share the launch decision' : 'Knowledge that stays with you'}</p><small>{isDaily ? 'To the product team / Due today' : 'Available to both conversational spaces.'}</small><span className="lp-commitment-status">{isDaily ? 'Awaiting your decision' : 'Independent conversation histories'}</span></div>
          </aside>
        </div>
      </div>
      <figcaption id="product-caption"><span className="lp-caption-label"><span className="lp-context-dot" />A look inside ActFlow</span><span>Interactive product preview. Illustrative content, not live workspace data.</span></figcaption>
    </figure>
  )
}

function DemoPreview() {
  const [loadVideo, setLoadVideo] = useState(false)
  return (
    <div className="lp-demo-screen">
      {PRODUCT_DEMO_YOUTUBE_EMBED_URL && loadVideo ? (
        <iframe src={PRODUCT_DEMO_YOUTUBE_EMBED_URL} title="ActFlow product demo" allow="encrypted-media; picture-in-picture; fullscreen" referrerPolicy="no-referrer" loading="lazy" allowFullScreen />
      ) : (
        <>
          <div className="lp-demo-corner"><BrandMark /><span>ActFlow<span>PRODUCT WALKTHROUGH</span></span></div>
          <div className="lp-demo-center">
            {PRODUCT_DEMO_YOUTUBE_EMBED_URL ? <button className="lp-demo-play" type="button" onClick={() => setLoadVideo(true)} aria-label="Load ActFlow product demo"><Icon name="play" /></button> : <span className="lp-demo-play" aria-hidden="true"><Icon name="play" /></span>}
            <p>{PRODUCT_DEMO_YOUTUBE_EMBED_URL ? 'Watch the product walkthrough' : 'Product demo coming soon'}</p>
            <span>A closer look at a calmer way to work.</span>
          </div>
          <span className="lp-demo-bottom">FROM CONTEXT TO CLARITY</span>
          <span className="lp-demo-frame-mark" aria-hidden="true" />
        </>
      )}
    </div>
  )
}

export function HomePage() {
  const auth = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!menuOpen) return
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setMenuOpen(false)
        menuButton.current?.focus()
      }
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [menuOpen])

  if (auth.user) return <Navigate to="/start" replace />

  return (
    <div className="landing-page">
      <a className="lp-skip-link" href="#landing-main">Skip to main content</a>
      <header className="lp-header">
        <div className="lp-container lp-header-inner">
          <Link className="lp-brand" to="/" aria-label="ActFlow home" onClick={() => setMenuOpen(false)}><BrandMark />ActFlow</Link>
          <button className="lp-menu-toggle" ref={menuButton} type="button" aria-label={menuOpen ? 'Close navigation' : 'Open navigation'} aria-controls="landing-navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}><Icon name={menuOpen ? 'close' : 'menu'} /></button>
          <nav className={`lp-navigation${menuOpen ? ' is-open' : ''}`} id="landing-navigation" aria-label="Landing navigation">
            <div className="lp-nav-links"><a href="#product" onClick={() => setMenuOpen(false)}>Product</a><a href="#features" onClick={() => setMenuOpen(false)}>Features</a><a href="#how-it-works" onClick={() => setMenuOpen(false)}>How it works</a><a href="#demo" onClick={() => setMenuOpen(false)}>View Demo</a></div>
            <div className="lp-nav-actions"><Link className="lp-sign-in" to="/login">Sign In</Link><Link className="lp-button lp-button-small" to="/register">Get Started<Icon name="arrow" /></Link></div>
          </nav>
        </div>
      </header>

      <main id="landing-main" tabIndex={-1}>
        <section className="lp-hero lp-container" aria-labelledby="hero-heading">
          <div className="lp-hero-copy">
            <p className="lp-eyebrow"><span className="lp-context-dot" />AI EXECUTIVE ASSISTANT &amp; ORGANIZATIONAL WORKSPACE</p>
            <h1 id="hero-heading">Your business moves.<br /><span>ActFlow keeps it in sync.</span></h1>
            <p className="lp-hero-description">An AI-powered executive workspace that connects your conversations, commitments, meetings and business context. Less catching up. More moving forward.</p>
            <div className="lp-hero-actions"><Link className="lp-button" to="/register">Get Started<Icon name="arrow" /></Link><a className="lp-button lp-button-secondary" href="#demo"><Icon name="play" />View Demo</a></div>
          </div>
          <WorkspacePreview />
          <div className="lp-audience"><p>Clarity for you.<br /><strong>Continuity for your team.</strong></p><div><span>Founders</span><span>Executives</span><span>Managers</span><span>Teams</span></div></div>
        </section>

        <section className="lp-demo lp-container" id="demo" aria-labelledby="demo-heading">
          <div className="lp-section-intro"><p className="lp-eyebrow">THE PRODUCT, IN MOTION</p><h2 id="demo-heading">See ActFlow<br />in action.</h2><p>From a busy morning to a thoughtful next step. See how your assistant brings context to the work in front of you.</p><a className="lp-text-link" href="#features">Explore the capabilities<Icon name="arrow" /></a></div>
          <DemoPreview />
        </section>

        <section className="lp-features lp-container" id="features" aria-labelledby="features-heading">
          <div className="lp-section-heading"><p className="lp-eyebrow">MORE THAN A CHAT WINDOW</p><h2 id="features-heading">Your work has context.<br /><span>Your assistant should, too.</span></h2><p>Designed to connect the dots, not add another place to keep track of them.</p></div>
          <div className="lp-feature-pair">
            <article className="lp-feature-assistant">
              <span className="lp-feature-icon"><Icon name="spark" /></span><h3>AI Executive Assistant</h3><p className="lp-feature-statement">Less explaining.<br />More understanding.</p><p className="lp-feature-copy">Context-aware conversations grounded in your business. Think strategically in General Assistant, or work through the day in Daily Workspace.</p>
              <div className="lp-context-illustration" aria-label="Illustrative context-aware conversation"><span className="lp-illustration-label">THE CONVERSATION HAS CONTEXT</span><div className="lp-context-question">What's the right next move?</div><div className="lp-context-answer"><BrandMark /><p>Start with the decision that<br />unblocks your team.</p></div><div className="lp-context-tags"><span>Business knowledge</span><span>Current priorities</span></div></div>
            </article>
            <article className="lp-feature-memory">
              <span className="lp-feature-icon"><Icon name="memory" /></span><h3>Business Memory</h3><p className="lp-feature-statement">Your knowledge.<br />Not lost in a thread.</p><p className="lp-feature-copy">Give important business knowledge an organized home. Shared, authorized context across two independent conversational spaces.</p>
              <div className="lp-memory-illustration" aria-label="Illustrative business memory categories"><div><span className="lp-memory-node" /><Icon name="memory" /><span>Founder profile<small>How you work. What matters.</small></span></div><div><span className="lp-memory-node" /><Icon name="memory" /><span>Business knowledge<small>Your organization, in context.</small></span></div><div><span className="lp-memory-node" /><Icon name="memory" /><span>Recent operations<small>The thread of work, preserved.</small></span></div></div>
            </article>
          </div>
          <article className="lp-feature-daily">
            <div><span className="lp-feature-icon"><Icon name="daily" /></span><h3>Daily Workspace</h3><p className="lp-feature-statement">A clear place to<br />start your day.</p><p className="lp-feature-copy">Bring priorities, tasks, meetings and commitments into view. See the next action without losing sight of the bigger obligation.</p></div>
            <div className="lp-day-illustration" aria-label="Illustrative daily workspace"><p>YOUR DAY, CONNECTED<span>EXAMPLE</span></p><div><span className="lp-day-time">09:00</span><Icon name="check" /><span>Review the launch plan<small>Task / Prepare for the decision</small></span></div><div><span className="lp-day-time">10:30</span><Icon name="calendar" /><span>Product launch review<small>Meeting / Arrive with context</small></span></div><div><span className="lp-day-time">Today</span><Icon name="commitment" /><span>Share the launch decision<small>Commitment / Close the loop</small></span></div></div>
          </article>
          <div className="lp-feature-connected">
            <article><span className="lp-feature-icon"><Icon name="mail" /></span><div><h3>Email Intelligence</h3><p>Find the action behind the email.</p><span>Understand what needs your attention, what is waiting on someone else, and what is simply good to know.</span></div></article>
            <article><span className="lp-feature-icon"><Icon name="calendar" /></span><div><h3>Calendar Intelligence</h3><p>Go into the room with context.</p><span>Understand what's coming up and prepare with relevant business knowledge, priorities and open commitments.</span></div></article>
          </div>
          <article className="lp-feature-control" id="controlled-actions">
            <div className="lp-control-copy"><span className="lp-feature-icon"><Icon name="shield" /></span><div><h3>Controlled AI Execution</h3><p>Intelligent assistance.<br /><strong>Intentional action.</strong></p><span>ActFlow proposes. You review the exact details and approve consequential actions. A draft is never permission to send.</span></div></div>
            <ol className="lp-approval-flow"><li><span>01</span>AI proposes</li><li><span>02</span>You review</li><li><Icon name="check" />You approve</li></ol>
          </article>
        </section>

        <section className="lp-how lp-container" id="how-it-works" aria-labelledby="how-heading">
          <div className="lp-section-heading"><p className="lp-eyebrow">A NATURAL WAY TO WORK</p><h2 id="how-heading">From context<br /><span>to forward motion.</span></h2><p>A connected workspace. A thoughtful assistant. You at the helm.</p></div>
          <ol className="lp-workflow">
            {workflow.map((step, index) => (
              <li key={step.title}>
                <span className="lp-step-number">{String(index + 1).padStart(2, '0')}</span>
                <div><h3>{step.title}</h3><p>{step.copy}</p></div>
              </li>
            ))}
          </ol>
        </section>

        <section className="lp-closing" aria-labelledby="closing-heading">
          <div className="lp-container">
            <BrandMark />
            <p className="lp-eyebrow">LESS FRICTION. MORE FLOW.</p>
            <h2 id="closing-heading">Move forward.<br /><span>Without losing the thread.</span></h2>
            <p>Bring your business context, conversations and commitments<br className="lp-desktop-break" /> into a workspace designed to work with you.</p>
            <Link className="lp-button lp-button-accent" to="/register">Get Started<Icon name="arrow" /></Link>
            <span className="lp-closing-sign-in">Already have an account? <Link to="/login">Sign In<Icon name="arrow" /></Link></span>
          </div>
        </section>
      </main>

      <footer className="lp-footer lp-container">
        <div className="lp-footer-grid">
          <div>
            <Link className="lp-brand" to="/" aria-label="ActFlow home"><BrandMark />ActFlow</Link>
            <p>Your business, in context.<br />Your next move, in focus.</p>
          </div>
          <div>
            <p className="lp-footer-label">PRODUCT</p>
            <a href="#product">Product overview</a>
            <a href="#features">Features</a>
            <a href="#how-it-works">How it works</a>
            <a href="#demo">View Demo</a>
          </div>
          <div>
            <p className="lp-footer-label">YOUR WORKSPACE</p>
            <Link to="/login">Sign In</Link>
            <Link to="/register">Sign Up</Link>
          </div>
          <div className="lp-footer-legal">
            <p className="lp-footer-label">LEGAL</p>
            <details><summary>Privacy Policy</summary><p>The Privacy Policy is not yet published. This is a placeholder, not a legal policy.</p></details>
            <details><summary>Terms of Service</summary><p>The Terms of Service are not yet published. This is a placeholder, not a legal agreement.</p></details>
          </div>
        </div>
        <div className="lp-footer-bottom">
          <span>&copy; {COPYRIGHT_YEAR} ActFlow</span>
          <span>Built around your context. Guided by your decisions.</span>
        </div>
      </footer>
    </div>
  )
}
