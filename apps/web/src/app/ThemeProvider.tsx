import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import * as Tooltip from "@radix-ui/react-tooltip";

import {
  DEFAULT_THEME,
  getTheme,
  isTheme,
  themes,
  type Theme,
} from "../themes/registry";
export { themes } from "../themes/registry";
export type { Theme } from "../themes/registry";
const KEY = "skillsmap.ui.theme.v1";
const ThemeContext = createContext<{
  theme: Theme;
  setTheme: (theme: Theme) => void;
}>({ theme: DEFAULT_THEME, setTheme: () => {} });
export const useTheme = () => useContext(ThemeContext);

export default function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const value = localStorage.getItem(KEY);
      return isTheme(value) ? value : DEFAULT_THEME;
    } catch {
      return DEFAULT_THEME;
    }
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.themeBase = getTheme(theme).base;
    document.documentElement.dataset.colorScheme = getTheme(theme).colorScheme;
    try {
      localStorage.setItem(KEY, theme);
    } catch {
      /* The theme remains usable when storage is unavailable. */
    }
  }, [theme]);
  return (
    <ThemeContext.Provider
      value={{
        theme,
        setTheme: (value) => {
          if (isTheme(value)) setTheme(value);
        },
      }}
    >
      <Tooltip.Provider delayDuration={500}>{children}</Tooltip.Provider>
    </ThemeContext.Provider>
  );
}

export function ThemeSwitcher() {
  const { theme, setTheme } = useTheme();
  return (
    <label className="theme-switcher">
      <span>主题</span>
      <select
        aria-label="界面主题"
        value={theme}
        onChange={(e) => setTheme(e.target.value as Theme)}
      >
        {themes.map((t) => (
          <option key={t.id} value={t.id}>
            {t.label}
          </option>
        ))}
      </select>
    </label>
  );
}
