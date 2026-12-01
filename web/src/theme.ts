import { createTheme } from '@mantine/core';

// System fonts only: no external font downloads (the app runs on the GASCO intranet).
// Segoe UI and Tahoma both render Arabic well on Windows.
const fontStack = '"Segoe UI", Tahoma, "Noto Sans Arabic", Arial, sans-serif';

export const theme = createTheme({
  primaryColor: 'teal',
  fontFamily: fontStack,
  headings: { fontFamily: fontStack },
});
