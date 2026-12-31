# Groups, plans and course packages: the dry run

A rehearsal of what the `groups` branch adds (migrations 0022-0027), on the rehearsal copy or the live server after
the upgrade (docs/RELEASING.md, "Upgrade to groups"): groups and group admins, joining, roles in a group, a co-teacher
from another group, plans per group and the group's pool, the illustrative projects on an education site, course
packages with marking guides, and the manual. About two hours with five people; each notes what was unclear or wrong
on the findings sheet at the end.

The steps follow the user guides (docs/guide/ADMIN.md, CLASSES.md, PACKAGES.md); "expected" says what each person
should see. When something differs, note the step number, what happened and a screenshot, and go on.

## Before the session (site admin)

- [ ] `python -m prayoga_server.upgrade_check compare` after the upgrade: "OK: everyone reaches what they reached
  before"; note the student-only members (0023) and the retired group leads (0024) it lists.
- [ ] `python -m prayoga_server.live_check`: no FAIL; "site type" as intended (`both` on prayoga-qp.in).
- [ ] People: a site admin (SA); for group A ("IIT Bombay", made by the upgrade) a group admin (GA), a teacher (T),
  a TA from another institute (X); two test students (S1, S2). For group B a group admin (GB) - one person may play
  GB in a second browser profile.
- [ ] A small course package file for step 7 (e.g. exported from a test class on the copy).

## 1. Groups (site admin, then the group admins)

1. SA: **Admin → Groups → New group** "Group B" (kind lab, an e-mail domain, approval required). Appoint GB as its
   group admin (group page → Members → Add someone → Group admin). Expected: both groups listed with their counts.
2. GA: **Admin** shows Users, Teacher requests, Classes, Studies, Groups and Reports - not plans, limits, jobs or
   other people's projects. The Users list has no "Site role" column. GA's group page lists IIT Bombay's members.
3. GB: sees only Group B and its people. Opening a user of IIT Bombay by address (`/admin/users/<id>`) gives
   "not found".
4. A test account whose address has Group B's domain signs up. Expected: GB sees it waiting to join (marked "New
   account" where new accounts wait for approval); **Approve**: the account can work at once - no site admin needed
   (Admin → Reports: "approved by <GB> for Group B").

## 2. Roles in a group (group admin)

1. GA: on IIT Bombay's page, switch **Teacher** on for T (if not yet), **Study coordinator** for nobody new.
   Expected: T's user page shows "Roles in IIT Bombay: Teacher".
2. GA: **Make student-only** on one test account, then **Make a full member** again. Both are in the audit log
   (Admin → Reports) with the group.
3. GB: cannot switch anything for IIT Bombay's members.

## 3. A class with a co-teacher from another group (teacher, TA, students)

1. T: **Classes → New class** "Groups dry run" - the group picker shows IIT Bombay. Open it.
2. T: People → **Add a TA**: X (a member of Group B only). Expected: X is listed as TA, "outside the group"; X sees the
   class and nothing else of IIT Bombay. GA sees X on the class's People tab and could remove them.
3. S1, S2 join with the code; T approves. Expected: both become student-only members of IIT Bombay (GA's group page);
   where new accounts wait for approval, a new student's account is approved with the class (no site admin needed).

## 4. Plans per group and the pool (site admin, group admin)

1. GA: group page → **Plans**: set Base "CPU-hours per month" below the site's value, Save. Expected: T's **My plan
   & usage** says "IIT Bombay's values of the Base plan" with the new value.
2. GA: a value above the cap. Expected: "… ask a site admin to raise the cap".
3. SA: on the same tab, the **Cap** column: type a higher value for that limit, or type the value above the cap and
   choose **Raise the cap to … too**. Expected: saved; GA now may go up to it.
4. SA: below the table, a pool cap "Jobs today" of 2. T runs three small calculations. Expected: the third is
   refused naming IIT Bombay's pool. Remove the pool cap again.

## 5. Illustrative projects on an education site (only where a site runs as `edu`)

1. GA: group page → **Illustrative projects**: open two. Expected: a member who is not a student sees exactly those
   two; a student in an open class sees none (the note says why: the open class, and what the group allows).
2. T: **Grant example…** lists only the group's two. With none opened it says "IIT Bombay has not opened any
   illustrative projects yet: ask a group admin" and Grant is off.

## 6. Marking guides (teacher, TA, student)

1. T: a new assignment in the class with one question; the question's **Edit** → **Marking guide** "about 1.8 eV".
   Expected: the guide shows under the question for T and X (TA), never in S1's assignment page.
2. T: **Show marking guides to students** = "After the marks are released". Open the assignment; S1 answers and
   submits; X marks it (the guide is beside the question in the marking panel, folded) and releases the marks.
   Expected: S1's submission page now shows the guide under the question (and in its print); before the release it
   did not. With "Never" it never shows; with "Always" it shows from the submission on.

## 7. Course packages (teacher, group admin, site admin)

1. T: Assignments → **Export as course package…**: tick the assignment, key "dry-run", version 1, **Download the
   file** and **Add to My library**. Expected: a `dry-run-v1.prayoga-course` file; **Course packages** shows it under
   My library.
2. GA: **Course packages → Add a package…** into the IIT Bombay library (the prepared file). Expected: T sees it under
   the group's library; GB does not.
3. T: in a second class (or the same), **From a course package…** → the group's package, tick one assignment, **Use
   in my class**. Expected: a draft with its questions, marking guide and setting, and a starting project in T's own
   projects. "From the course package … v1".
4. GA adds version 2 of **the same key** as the package T used (the line "From the course package <key> v1
   (<library>)" names it). Expected: T's assignment shows "v2 available"; it has not changed.
5. T: **Import and use in class** with the prepared file. Expected: drafts again; the file is in My library.
6. S1: **Course packages** is not in S1's menu; `/packages` shows no package and no way to add one.

## 8. The manual and the menu (everyone)

1. **Manual** in the menu opens the user guides; links between pages (e.g. Classes → Course packages) stay in the
   app; `/manual` also opens signed out (the about page's top bar and footer link it).
2. The menu fills the window's height; its last line "About PRAYOGA · Support" opens the credit line, contact,
   release note and copyright on a click.

## Afterwards (site admin)

- [ ] Delete the test packages from the libraries, close the test classes; set the plans and caps back.
- [ ] `live_check` again; collect the findings sheets.

## Findings sheet

| Step | Who | What happened (and what was expected) | Screenshot |
| --- | --- | --- | --- |
| | | | |

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
