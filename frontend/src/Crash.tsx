import { Component, type ReactNode } from "react";
import { shouldReload } from "./outdated";

/** Shown instead of an empty page if a screen breaks, for example when a part of the app could not be downloaded. */
export class Crash extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: Error) { if (shouldReload(error, Date.now(), sessionStorage)) location.reload(); }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="app"><main><div className="hero" role="alert">
        <h1>Something went wrong</h1>
        <p className="lede">Your notes and progress are saved in this browser. Reload the page to go on.</p>
        <button className="dark" onClick={() => location.reload()}>Reload</button>
      </div></main></div>
    );
  }
}
