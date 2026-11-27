"use client";
// The start page (from the prototype): kicker, the question, the two cases, "Enter the story", the
// key hint, team and guide. Team, guide, department and the case dates come from metrics.json,
// the same source as the hero beat; nothing here is a new number.
import type { RefObject } from "react";
import { getMetric } from "@/lib/core";
import { M } from "@/components/ui";

export default function StartPage({ onEnter, buttonRef, rootRef, on }: {
  onEnter: () => void; buttonRef: RefObject<HTMLButtonElement | null>; rootRef: RefObject<HTMLElement | null>; on: boolean;
}) {
  const authors = getMetric("team.authors").value as string[];
  const guide = String(getMetric("team.guide").value);
  const dept = String(getMetric("team.dept").value).split(",").map((s) => s.trim()).filter((s) => s && s !== "Bengaluru");
  return (
    <section ref={rootRef} className={`intro-start${on ? " on" : ""}`} aria-hidden={!on} data-start-page>
      <div className="S intro-kicker">Major project · {dept.join(" · ")}</div>
      <h1 className="S">When disaster strikes, where do rescuers go, and <em>how do they get there safely?</em></h1>
      <div className="S intro-cases">
        <div className="intro-chip"><span className="intro-dot f" /><b>Assam floods</b> · <M id="a24.post_date" className="no-underline" /></div>
        <div className="intro-chip"><span className="intro-dot l" /><b>Wayanad landslide</b> · <M id="ls.wayanad_date" className="no-underline" /></div>
      </div>
      <div className="S">
        <button ref={buttonRef} type="button" className="intro-enter" onClick={onEnter} aria-label="Enter the story" data-intro-enter tabIndex={on ? 0 : -1}>
          Enter the story
          <span className="arr" aria-hidden>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
          </span>
        </button>
      </div>
      <div className="S intro-hint">Press <kbd>Enter</kbd> · arrow keys step through the story · <kbd>M</kbd> sound · <kbd>B</kbd> music · <kbd>F</kbd> fullscreen</div>
      <div className="S intro-team"><b>{authors.filter((a) => a !== guide).join(" · ")}</b><br />Guide: {guide}</div>
    </section>
  );
}
