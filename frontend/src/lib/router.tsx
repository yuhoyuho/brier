import { useEffect, useState, type AnchorHTMLAttributes, type MouseEvent } from "react";

// Minimal history router (decision D-i): three routes, no router dependency.
const NAVIGATE = "brier:navigate";

export type Location = { pathname: string; search: string };

const current = (): Location => ({ pathname: window.location.pathname, search: window.location.search });

export function navigate(to: string): void {
  const samePath = new URL(to, window.location.href).pathname === window.location.pathname;
  window.history.pushState(null, "", to);
  window.dispatchEvent(new Event(NAVIGATE));
  // A filter change keeps the page; a new screen starts at the top with focus on its heading.
  if (!samePath) {
    window.scrollTo(0, 0);
    window.requestAnimationFrame(() => document.querySelector<HTMLElement>("main h2")?.focus());
  }
}

export function useLocation(): Location {
  const [location, setLocation] = useState(current);
  useEffect(() => {
    const update = () => setLocation(current());
    window.addEventListener("popstate", update);
    window.addEventListener(NAVIGATE, update);
    return () => {
      window.removeEventListener("popstate", update);
      window.removeEventListener(NAVIGATE, update);
    };
  }, []);
  return location;
}

export type Route =
  | { name: "dashboard" }
  | { name: "eval-rows"; runId: string }
  | { name: "ticker"; code: string }
  | { name: "not-found" };

export function matchRoute(pathname: string): Route {
  if (pathname === "/" || pathname === "") return { name: "dashboard" };
  const evalRows = /^\/runs\/([^/]+)\/eval-rows\/?$/.exec(pathname);
  if (evalRows?.[1]) return { name: "eval-rows", runId: decodeURIComponent(evalRows[1]) };
  const ticker = /^\/tickers\/([^/]+)\/?$/.exec(pathname);
  if (ticker?.[1]) return { name: "ticker", code: decodeURIComponent(ticker[1]) };
  return { name: "not-found" };
}

export function Link({ to, onClick, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { to: string }) {
  const handle = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event);
    if (
      event.defaultPrevented || event.button !== 0 || rest.target || rest.download !== undefined ||
      event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
    ) {
      return;
    }
    event.preventDefault();
    navigate(to);
  };
  return <a href={to} onClick={handle} {...rest} />;
}
