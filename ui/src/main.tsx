import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import Bootstrap from './features/CollectionsApp'
import './i18n.ts';
import 'katex/dist/katex.min.css';



createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Bootstrap />
  </StrictMode>
)
