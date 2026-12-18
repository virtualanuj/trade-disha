import { useCallback, useLayoutEffect, useState } from 'react'

export type Theme = 'dark' | 'light'

const STORAGE_KEY = 'tradedisha.theme'

/** the theme last chosen in this browser: dark unless 'light' was stored or storage fails */
function readStored(): Theme {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'light' ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
}

/**
 * The page's theme and its toggle. Set as `data-theme` on `<html>`, which the CSS variables
 * follow, and remembered in this browser.
 */
export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(readStored)

  // a layout effect: React runs it before any child's effects, and the price chart's read
  // the theme's colours from the CSS variables, so they must see the new theme
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem(STORAGE_KEY, theme)
    } catch {
      // storage unavailable; theme still applies for this page load
    }
  }, [theme])

  const toggle = useCallback(() => {
    setTheme((t) => (t === 'dark' ? 'light' : 'dark'))
  }, [])

  return [theme, toggle]
}
