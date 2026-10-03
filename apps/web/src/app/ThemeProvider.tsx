import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import * as Tooltip from "@radix-ui/react-tooltip";

export type Theme = "game" | "water" | "galaxy";
const KEY = "skillsmap.ui.theme.v1";
export const themes: { id: Theme; label: string }[] = [
  { id: "game", label: "游戏天赋图" },
  { id: "water", label: "浅绿水面" },
  { id: "galaxy", label: "知识星空" },
];
const ThemeContext = createContext<{
  theme: Theme;
  setTheme: (theme: Theme) => void;
}>({ theme: "game", setTheme: () => {} });
export const useTheme = () => useContext(ThemeContext);

export default function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const value = localStorage.getItem(KEY);
      return themes.some((t) => t.id === value) ? (value as Theme) : "game";
    } catch {
      return "game";
    }
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(KEY, theme);
    } catch {
      /* The theme remains usable when storage is unavailable. */
    }
  }, [theme]);
  return (
    <ThemeContext.Provider value={{ theme, setTheme }}>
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
