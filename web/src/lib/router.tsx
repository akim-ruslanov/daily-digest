import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

export type Route =
  | { view: "overview" }
  | { view: "daily" }
  | { view: "one-off" }
  | { view: "latest" }
  | { view: "report"; stem: string };

export function parseRoute(pathname: string): Route {
  const clean = pathname.replace(/\/+$/, "") || "/";
  if (clean === "/" || clean === "/index.html") return { view: "overview" };
  if (clean === "/daily" || clean === "/daily.html") return { view: "daily" };
  if (clean === "/one-offs" || clean === "/one-offs.html") return { view: "one-off" };
  if (clean === "/latest" || clean === "/latest.html") return { view: "latest" };
  const match = clean.match(/^\/reports\/([^/]+?)(?:\.html)?$/);
  if (match) {
    return { view: "report", stem: decodeURIComponent(match[1]) };
  }
  return { view: "overview" };
}

interface RouterContextValue {
  route: Route;
  navigate: (path: string, replace?: boolean) => void;
}

const RouterContext = createContext<RouterContextValue | null>(null);

export function RouterProvider({ children }: { children: React.ReactNode }) {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.pathname));

  const navigate = useCallback((path: string, replace = false) => {
    if (replace) {
      window.history.replaceState(null, "", path);
    } else {
      window.history.pushState(null, "", path);
    }
    setRoute(parseRoute(path));
    window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  useEffect(() => {
    const onPop = () => setRoute(parseRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  return <RouterContext.Provider value={{ route, navigate }}>{children}</RouterContext.Provider>;
}

export function useRouter(): RouterContextValue {
  const ctx = useContext(RouterContext);
  if (!ctx) throw new Error("useRouter must be used inside RouterProvider");
  return ctx;
}

interface LinkProps extends Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>, "href"> {
  to: string;
}

export function Link({ to, onClick, children, ...rest }: LinkProps) {
  const { navigate } = useRouter();

  const handleClick = (e: React.MouseEvent<HTMLAnchorElement>) => {
    onClick?.(e);
    if (
      e.defaultPrevented ||
      e.button !== 0 ||
      e.metaKey ||
      e.ctrlKey ||
      e.shiftKey ||
      e.altKey
    ) {
      return;
    }
    e.preventDefault();
    navigate(to);
  };

  return (
    <a href={to} onClick={handleClick} {...rest}>
      {children}
    </a>
  );
}
