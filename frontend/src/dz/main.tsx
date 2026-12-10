// Einstieg der neuen Seite (dz.html). Schrift aus dem eigenen Build (IBM Plex, Lizenz OFL) — nichts von fremden Servern.
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/latin-500.css'
import './dz.css'

import React from 'react'
import ReactDOM from 'react-dom/client'

import App from './App'

ReactDOM.createRoot(document.getElementById('dz')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
