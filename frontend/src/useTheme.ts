import { useCallback, useLayoutEffect, useState } from "react";

const THEME_KEY = "opencubex.theme";

function readTheme(): "light" | "dark" {
  try {
    return window.localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

// Chat and the standalone run monitor mount separately.
export function useTheme() {
  const [theme, setTheme] = useState(readTheme);

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      // The theme still works for this page when storage is unavailable.
    }
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme(current => current === "light" ? "dark" : "light");
  }, []);

  return { theme, toggleTheme };
}
