# Navigation: three proposals

Status: **direction chosen (D, combined), waiting for the test.** On 2026-12-24 the product owner chose to combine
the proposals: A's sidebar as the frame, C's search on top, and B's "My work" as the first item. That is variant
**D**. The current bar stays the default until five people have done the test below.

All five variants run in the app on the same data. Switch between them with the pill at the bottom of the screen,
or open `http://localhost:5173/?nav=d` (or `a`, `b`, `c`, `current`). The browser remembers the choice. Build the
demo data with `scripts/demo.py` ([DEMO.md](../DEMO.md)).

## What is wrong today

![Current navigation](../img/nav/current.png)

Found by reading the code and using the app as each demo role. No user test has been run.

| # | Problem | Evidence |
|---|---|---|
| 1 | **Too many flat choices.** 15 destinations, 8 in the bar and 7 behind "More", with no grouping. The bar has run out of room; "More" hides pages by space, not by meaning | `components/Navbar.tsx` |
| 2 | **The order of the work is invisible.** The real chain is publication → triage → impact → review → action → evidence → register. The bar lists nouns (Alerts, Reviews, Actions, Obligations) and never says which comes first | Same |
| 3 | **Nothing says where work waits.** Counts live only on the Dashboard. To find what needs you, you open pages one by one | `pages/Dashboard.tsx` |
| 4 | **Two names for one thing.** Alerts and Reviews both show impact items: the first grouped by alert, the second as a queue | `pages/Alerts.tsx`, `pages/Reviews.tsx` |
| 5 | **Not role-aware.** A viewer sees Pipeline and Addendum, which they cannot use; an analyst sees Reviews, which only an officer can act on | The API refuses; the nav does not know |
| 6 | **Hard to read.** Labels are 10 px, inactive ones white at 50% on navy: contrast about 4.3:1, under the 4.5:1 WCAG AA minimum for normal text | `linkClass` in `Navbar.tsx` |
| 7 | **No way to find a record.** A document, an obligation or an action can only be reached by opening its page and scrolling. Nothing was in the URL either, so a record could not be linked or shared | All pages kept selection in component state |

## What the research says

- **Many top-level items favour a vertical, left-side menu.** It holds as many items as needed, it is easy to
  scan, and users know the pattern. The cost is horizontal space, and a long menu runs below the fold
  ([NN/g, vertical navigation](https://www.nngroup.com/articles/vertical-nav/)). Top bars end up with an
  overflow "More" when the product grows ([LinkedIn: top vs side navigation in complex products](https://nl.linkedin.com/in/tbergmans)).
- **A work queue is designed for triage, not for reading.** Settle what it contains (only what this user can
  act on) before designing rows, and sort oldest or most urgent first. Workday renamed its Inbox to
  "My Tasks", and Process Street renamed its Inbox to "My Work"
  ([SaaSFrame: inbox design](https://www.saasframe.io/md/blog/saas-inbox-design-examples);
  [Workday](https://newsroom.lmu.edu/administrative/workday-inbox-is-now-my-tasks/);
  [Process Street](https://www.process.st/?p=88692)).
- **Ctrl/⌘K command palettes** combine navigation, search and actions in one input, and help power users in
  complex apps. Discoverability needs a visible entry point that shows the shortcut, and the accessible
  pattern is a WAI-ARIA combobox with a listbox
  ([Chameleon: ⌘K search](https://chameleon.io/patterns/cmd-k-search);
  [MacStories](https://www.macstories.net/linked/command-k-bars-as-a-modern-interface-pattern/);
  [UX patterns: command palette](https://skills.sh/thedaviddias/ux-patterns-for-developers/command-palette)).
  Most of these sources are vendor blogs, not research.
- **Object- versus task-oriented structure.** Navigation built around nouns, with contextual links between
  related objects, complements task flows rather than replacing them
  ([A List Apart: object-oriented UX](https://alistapart.com/article/object-oriented-ux/);
  [UX Mastery](https://uxmastery.com/object-focused-vs-task-focused/)).

## The proposals

All three read one model (`frontend/src/nav/model.ts`):
- every page with its stage of the work and the minimum role;
- a one-line description;
- the count that says something waits there.

They share the same live counts (`useNavCounts`), shown only to a role that can act on them. Every proposal
fixes problems 5 and 6: pages are hidden from roles that cannot use them, and labels are 13–14 px with higher
contrast.

### A · Grouped sidebar

![Proposal A](../img/nav/a-sidebar.png)

A left sidebar grouped by stage (Overview, Monitor, Assess, Act, Prove, Tools, Admin), with live counts. The count
on Actions turns red when one is overdue. It collapses to icons.

- **Fixes:** 1, 2, 3, 5, 6. Groups make the order of the work visible, and counts show where work waits.
- **Costs:** 236 px of width (64 px collapsed); pages with wide tables lose room. With 16 items the menu reaches the
  fold on a 1000 px screen.
- **Adoption risk:** low. Nothing changes inside the pages.

### B · My work

![Proposal B: inbox](../img/nav/b-inbox.png)
![Proposal B: hub tabs](../img/nav/b-hub-tabs.png)

A new **My work** page lists everything the signed-in person can act on:
- overdue actions;
- actions waiting for verification;
- publications to triage;
- suggested actions to review;
- obligations to confirm.

Overdue items come first, then the oldest. Each row has the verb ("Decide", "Verify") and links to the page.

An action you own or implemented shows as **blocked**, with the reason: another person must verify it. Above the
page, five hubs (My work, Regulations, Remediation, Register, Insights). The pages of the current hub appear as tabs
on a second row.

- **Fixes:** 3 best, then 1, 2 and 5. The top level stays at five choices however many pages are added.
- **Costs:** a new page to keep in step with every queue. Two levels to reach a page that is not your daily work.
- **Adoption risk:** medium. It changes the habit from "open a page" to "clear my queue". It fits officers and
  analysts better than viewers, who get an empty inbox with an explanation.

### C · Menus with descriptions, and search

![Proposal C: menus](../img/nav/c-menu.png)
![Proposal C: command palette](../img/nav/c-palette.png)

Four menus named after the stage (Assess, Act, Prove, Explore). Each item carries a one-line description of what
you do there, plus a count.

A visible **Search or jump to… Ctrl K** box opens a command palette. It finds:
- pages, by name or synonym ("remediation" → Actions);
- documents, by title, skipping baseline versions;
- obligations, by what they say;
- actions, by title, owner or department.

It works by keyboard: arrows move, Enter opens, Esc closes. `/` also opens it.

- **Fixes:** 7 (deep links), plus 1, 2, 3 and 5. Descriptions give each page a clear purpose before the user
  clicks it.
- **Costs:** menus hide their items until opened. The palette helps people who already know what they want; it
  does not teach a newcomer the flow.
- **Adoption risk:** low. The palette can sit on top of any layout.

### Side by side

| | Today | A · Sidebar | B · My work | C · Search | D · Combined |
|---|---|---|---|---|---|
| Choices at the top level | 8 + More | 16, grouped | 5 hubs | 5 (Dashboard + 4 menus) | 17, grouped, My work first |
| Shows the order of the work | no | yes, groups | partly, hubs | yes, menus | yes, groups |
| Says where work waits | no | counts per page | one queue, per person | counts per menu and page | both |
| Finds a record by name | no | no | no | yes | yes |
| Role-aware | no | yes | yes | yes | yes |
| Horizontal space | 44 px bar | 236 px column | 94 px, two rows | 52 px bar | 236 px column |
| New code to maintain | — | nav only | nav and one page | nav and palette | nav, one page and palette |

## D · Combined (chosen)

![Proposal D](../img/nav/d-combined.png)

- **Frame:** A's grouped sidebar, with live counts.
- **Search:** C's palette, opened from the box at the top of the sidebar, with Ctrl+K or `/`. It also finds My work.
- **First item:** B's My work, above the Dashboard. The brand stays on the Dashboard.
- **Known cost:** with My work and the search box, the Admin group falls below the fold on a 1000 px screen. Users
  is the only page there that needs a click; the palette reaches it too.

## The test, before removing the current bar

Five people, four tasks in each of the five variants, measuring time and the first page each person goes to.
**No session has been run yet.** The app records the sessions, but the people and the sessions are still to come.

### Run it

1. Build the demo data: `python -X utf8 scripts/demo.py --reset`. Sign in as **Marta Ruiz** (compliance officer).
   She is the only role that sees every task.
2. Open `http://localhost:5173/?study=1`. A moderator panel replaces the variant pill (`?study=0` removes it).
3. Type the participant number. The panel shows the order of the variants and the next task.
4. Read the task aloud and press **Start**. The panel switches to the variant, opens the Dashboard and starts the
   clock. Press **Done** when the participant completes the task, or **Gave up**.
5. After the five participants, press **CSV** and keep the file with the date. The results stay in this browser
   until **Clear** deletes them; nothing is sent anywhere.

![Moderator panel](../img/nav/study-panel.png)

### The tasks

Each starts from the Dashboard. The participant **points at** the control instead of using it, so the data does not
change and the database needs no reset between people.

| # | Task | A right first page |
|---|---|---|
| 1 | Find the action that is overdue, and say who owns it | Actions or My work |
| 2 | Find an action that is waiting to be verified, and point to where you would verify it | Actions or My work |
| 3 | Find the obligation that comes from article 48 Bis 1 of the Ley de Instituciones de Crédito | Obligations |
| 4 | An SEC rule on settlement (T+1) is waiting: go to where you would decide whether it applies | Triage or My work |

### What is recorded

For each task, the panel records:
- the participant;
- the position of the variant in that person's order;
- the variant and the task;
- the seconds taken;
- the **first page they went to**, and whether it was a right one;
- how many pages they opened;
- the outcome (done or gave up).

The "first click" is the first page they reach, by any means. Opening a menu does not count; a search result does.

### Reading the results

- **Order effects:** a person repeats the same four tasks five times, so they get faster whatever the navigation.
  The order rotates (participant 1 starts with Current, 2 with A, and so on), so each variant comes first once.
  Compare variants by the tasks done in **position 1** before comparing all of them.
- **Small sample:** five people is enough to see where navigation fails, not to prove that one variant is faster.
  Report counts, as in "4 of 5 found Obligations first", next to every rate. A difference of one person is noise.
- **Wrong first clicks:** read each one. It shows the label or group that misled the person, which a median time
  hides.
- **Who to test:** compliance analysts who have not seen the app. People who built it, or who watched the demo,
  already know the answers.

### Decision rule (proposed)

Remove the current bar if two conditions hold:
- In position 1, D gets at least as many right first clicks as Current.
- No task fails in D for two or more people.

Otherwise, fix the labels or groups the wrong clicks point to, and test again.

## Also changed, and found

- **Deep links:** `/documents?doc=<id>` opens a document, and `/obligations?tab=register&q=…` opens a tab with
  a search. Search results and inbox rows use them, and a record can now be shared by URL.
- **`is_baseline` in the documents API.** The palette uses it to skip reference versions.
- **Found on the Documents page, not fixed (outside navigation):**
  - Baseline versions are listed as if they were publications.
  - The before/after excerpts are cut mid-word, and often show the same opening words on both sides, so the
    change itself is not visible.
- **Alerts and Reviews** (problem 4) are still two pages. Merging them into one "Impact" page, with a
  by-alert / queue toggle, is the next step whichever option wins.

## Where the code is

| File | What |
|---|---|
| `frontend/src/nav/model.ts` | Pages, groups, roles, descriptions; matching |
| `frontend/src/nav/useNavCounts.ts` | Live counts per role |
| `frontend/src/nav/SidebarNav.tsx` | A, and D with `combined` |
| `frontend/src/nav/HubNav.tsx`, `nav/inbox.ts`, `pages/Inbox.tsx` | B |
| `frontend/src/nav/MenuNav.tsx`, `nav/CommandPalette.tsx`, `nav/palette.ts` | C |
| `frontend/src/nav/variant.tsx` | Prototype switch; remove it once one option is chosen |
| `frontend/src/nav/study.ts`, `nav/StudyPanel.tsx` | The test: tasks, variant order, recording, summary, CSV |
| `frontend/src/nav/nav.test.ts` | 19 tests: roles, counts, inbox order and the four-eyes block, palette, hub and menu coverage, the combined order, and the test's order, steps, scoring, summary and CSV |
