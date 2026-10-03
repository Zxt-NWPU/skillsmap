import {
  createContext,
  useContext,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import * as Tooltip from "@radix-ui/react-tooltip";
import { flushSync } from "react-dom";
import { resolveThemeLayout } from "../themes/theme-types";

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
  transitioning: boolean;
}>({ theme: DEFAULT_THEME, setTheme: () => {}, transitioning: false });
export const useTheme = () => useContext(ThemeContext);

export default function ThemeProvider({ children }: { children: ReactNode }) {
  const [transitioning, setTransitioning] = useState(false);
  const [curtain, setCurtain] = useState<"cover" | "reveal" | null>(null);
  const switching = useRef(false);
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const value = localStorage.getItem(KEY);
      return isTheme(value) ? value : DEFAULT_THEME;
    } catch {
      return DEFAULT_THEME;
    }
  });
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.themeBase = getTheme(theme).base;
    document.documentElement.dataset.themeLayout = resolveThemeLayout(
      getTheme(theme),
    );
    document.documentElement.dataset.colorScheme = getTheme(theme).colorScheme;
    try {
      localStorage.setItem(KEY, theme);
    } catch {
      /* The theme remains usable when storage is unavailable. */
    }
  }, [theme]);
  const switchTheme = async (value: Theme) => {
    if (!isTheme(value) || value === theme || switching.current) return;
    switching.current = true;
    const focused = document.activeElement as HTMLElement | null;
    const block = (event: Event) => {
      event.preventDefault();
      event.stopImmediatePropagation();
    };
    const events = [
      "pointerdown",
      "pointerup",
      "pointermove",
      "click",
      "dblclick",
      "keydown",
      "keyup",
      "wheel",
      "touchstart",
      "touchmove",
    ];
    events.forEach((name) =>
      document.addEventListener(name, block, { capture: true, passive: false }),
    );
    document.documentElement.dataset.themeSwitching = "true";
    flushSync(() => setTransitioning(true));
    const wait = (ms: number) =>
      new Promise<void>((resolve) => window.setTimeout(resolve, ms));
    try {
      if (
        matchMedia("(prefers-reduced-motion: reduce)").matches ||
        document.querySelector(".reduced-motion")
      ) {
        flushSync(() => setTheme(value));
        await wait(60);
      } else if (document.startViewTransition) {
        const transition = document.startViewTransition(() => {
          flushSync(() => setTheme(value));
        });
        // ready can reject independently when a browser skips or aborts a transition.
        // Observe all three promises so an optional visual effect never leaks a page error.
        await Promise.all([
          transition.ready,
          transition.updateCallbackDone,
          transition.finished,
        ]);
      } else {
        flushSync(() => setCurtain("cover"));
        await wait(350);
        flushSync(() => {
          setTheme(value);
          setCurtain("reveal");
        });
        await wait(350);
      }
    } catch {
      // Browsers may abort a visual transition when the page is hidden. Always finish the requested skin.
      flushSync(() => setTheme(value));
    } finally {
      events.forEach((name) => document.removeEventListener(name, block, true));
      delete document.documentElement.dataset.themeSwitching;
      switching.current = false;
      flushSync(() => {
        setTransitioning(false);
        setCurtain(null);
      });
      if (focused?.isConnected) focused.focus({ preventScroll: true });
      else
        document
          .querySelector<HTMLSelectElement>(".theme-switcher select")
          ?.focus({ preventScroll: true });
    }
  };
  return (
    <ThemeContext.Provider
      value={{
        theme,
        transitioning,
        setTheme: (value) => {
          void switchTheme(value);
        },
      }}
    >
      <Tooltip.Provider delayDuration={500}>
        <div
          className="theme-app"
          inert={transitioning}
          aria-busy={transitioning}
        >
          {children}
        </div>
        {transitioning && (
          <div
            className={`theme-transition-lock ${curtain ? `curtain-${curtain}` : ""}`}
            aria-live="polite"
            role="status"
          >
            <span>正在切换主题…</span>
          </div>
        )}
      </Tooltip.Provider>
    </ThemeContext.Provider>
  );
}

export function ThemeSwitcher() {
  const { theme, setTheme, transitioning } = useTheme();
  return (
    <label className="theme-switcher">
      <span>主题</span>
      <select
        aria-label="界面主题"
        value={theme}
        disabled={transitioning}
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
