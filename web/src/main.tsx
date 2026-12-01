import '@mantine/core/styles.css';

import { DirectionProvider, MantineProvider } from '@mantine/core';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';
import i18n, { applyDocumentLanguage, LANGUAGES, type Language } from './i18n';
import { theme } from './theme';

const lang = i18n.language as Language;
applyDocumentLanguage(lang);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DirectionProvider initialDirection={LANGUAGES[lang].dir} detectDirection={false}>
      <MantineProvider theme={theme}>
        <App />
      </MantineProvider>
    </DirectionProvider>
  </StrictMode>,
);
