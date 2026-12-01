import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';

import { DirectionProvider, MantineProvider } from '@mantine/core';
import { Notifications } from '@mantine/notifications';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router';

import { App } from './App';
import { AuthProvider } from './auth/AuthContext';
import i18n, { applyDocumentLanguage, LANGUAGES, type Language } from './i18n';
import { theme } from './theme';

const lang = i18n.language as Language;
applyDocumentLanguage(lang);

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DirectionProvider initialDirection={LANGUAGES[lang].dir} detectDirection={false}>
      <MantineProvider theme={theme}>
        <Notifications position="top-center" />
        <BrowserRouter>
          <AuthProvider>
            <App />
          </AuthProvider>
        </BrowserRouter>
      </MantineProvider>
    </DirectionProvider>
  </StrictMode>,
);
