import { useState } from 'react'
import './App.css'

const languages = [
  { code: 'en', name: 'English' },
  { code: 'hi', name: 'Hindi' },
  { code: 'ta', name: 'Tamil' },
  { code: 'te', name: 'Telugu' },
  { code: 'kn', name: 'Kannada' },
]

function App() {
  const [language, setLanguage] = useState<string | null>(
    () => localStorage.getItem('retaivo.language'),
  )
  const [developerOpen, setDeveloperOpen] = useState(false)
  const [typedCommand, setTypedCommand] = useState('')

  const chooseLanguage = (code: string) => {
    setLanguage(code)
    localStorage.setItem('retaivo.language', code)
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="brand">RETAIVO</p>
          <p className="subtitle">Store assistant</p>
        </div>
        <span className="demo-badge">DEMO MODE</span>
      </header>

      <section className="language-panel" aria-labelledby="language-title">
        <h1 id="language-title">Choose your language</h1>
        <div className="language-grid" role="radiogroup" aria-label="Languages">
          {languages.map((item) => (
            <button
              key={item.code}
              type="button"
              role="radio"
              aria-checked={language === item.code}
              className={language === item.code ? 'language-button selected' : 'language-button'}
              onClick={() => chooseLanguage(item.code)}
            >
              {item.name}
            </button>
          ))}
        </div>
      </section>

      <section className="voice-console" aria-label="Voice console">
        <button className="mic-button" type="button" aria-label="Start listening">MIC</button>
        <p className="voice-status">{language ? 'Ready' : 'Choose a language to begin'}</p>
      </section>

      <section className="typed-fallback">
        <label htmlFor="typed-command">Type a command</label>
        <div className="typed-row">
          <input
            id="typed-command"
            value={typedCommand}
            onChange={(event) => setTypedCommand(event.target.value)}
            placeholder="Example: Ramesh balance"
          />
          <button type="button" disabled={!typedCommand.trim()}>Send</button>
        </div>
      </section>

      <section className="developer-section">
        <button
          type="button"
          className="developer-toggle"
          aria-expanded={developerOpen}
          onClick={() => setDeveloperOpen((open) => !open)}
        >
          Developer panel {developerOpen ? '−' : '+'}
        </button>
        {developerOpen && (
          <div className="developer-panel">
            <p>Transport: None</p>
            <p>Request ID: —</p>
            <p>Provider status: STT off · TTS off · LLM off</p>
          </div>
        )}
      </section>
    </main>
  )
}

export default App
