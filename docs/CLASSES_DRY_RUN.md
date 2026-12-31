# Classes: the TAs' dry run

A rehearsal of one assignment cycle on the live server before students use it: a teacher, two TAs and three or four
test students go through joining, starting, answering, freezing and submitting, and the staff check the marks sheet
and the downloads. About 90 minutes. Each person notes what was unclear or wrong on the findings sheet at the end.

The steps follow the user guide (docs/guide/CLASSES.md); "expected" says what each person should see. When something
differs, note the step number, what happened and a screenshot, and go on.

## Before the session (administrator)

- [ ] `python -m prayoga_server.live_check` on the server: no FAIL (docs/RELEASING.md, "Upgrade day").
- [ ] Accounts: the teacher (T), two TAs (A1, A2), three or four students (S1-S4). The students sign up themselves
  with the tick box **"I'm joining PRAYOGA as a student in a course"**; the teacher's account gets the **Teacher**
  permission (Admin → the user's page, or approve their "I want to teach" request). Approve every account under
  Access requests.
- [ ] A template: one illustrative project's copy in the teacher's account with a finished calculation that has plots
  (e.g. a Properties band structure, an SKFitter fit, an NEGF transmission or a DFT run), so that freezing can be tried.
- [ ] Everyone has the sign-in address, their account and this page. Use a separate browser profile (or a private
  window) per account if one person plays two roles.

## 1. The class (teacher)

1. **Classes → New class**: title "Dry run", a term. Expected: a draft with a join code (ABCD-EFGH).
2. **Open the class**. Add A1 and A2 as TAs (People → **Add a TA**: e-mail address or exact name). Expected: they see the class with the role TA.
3. Share the join code with the students (chat or on screen).

## 2. Joining (students, then a TA)

1. S1-S4: **Classes → Join a class** → the code → a message (e.g. a roll number) → **Ask to join**. Expected: "asked".
2. A1: People → the requests → **Approve** S1, S2, S3; **Decline** S4. Expected: S4 gets a notice and may ask again with the code.
3. S4 asks again; A2 approves. Each student sets nothing else. Expected: four active students; the teacher sees the
   counts; the students' class page says the illustrative projects are hidden while the class is open.
4. Check: no student sees anything about a research study (it is off).

## 3. The assignment (teacher, then a TA)

1. **New assignment** from the template, a description, a due date about 40 minutes from now. **Add a question**:
   one asking for a number with a unit (e.g. a band gap in eV), one asking for a plot ("Freeze the band structure
   zoomed to ±2 eV"), and one with **"Numbers, figures and tables must be frozen from a run"** ticked.
2. **Preview as student**: the questions as a student sees them.
3. **Open** it. Expected: the students get a notice "New assignment" (and an e-mail if they kept mail notices on).
4. A1: edit one question's wording; expected: a new version of the question.

## 4. Working on it (students)

1. **Start**: a copy of the template opens in the student's own projects.
2. Run a small calculation in the copy (change one setting). Expected: it finishes within the class's resources.
3. Answers: type the number in the value box and the unit in the unit box; a word in the value box is refused.
4. **Freeze where you look**: on the result plot, zoom, then **Freeze & attach ▾** → the plot question. Expected: a
   note "Attached to Question n" with **Undo**; the frozen figure shows the zoom.
5. **Freeze & Attach…** under the answer that must be frozen: pick a named value or a table cell. Expected: the frozen
   value with where it came from.
6. S2: change a setting and run again after freezing. Expected: a yellow note says the frozen output may be out of
   date; re-freeze.
7. **Submit** with a note. S3 submits twice (the second submission is kept as well). S4 waits until after the due date
   and submits late. Expected: S4's submission is marked late with "late by" in the marks sheet; nothing is refused.
8. Every student: **Who has looked at my work** (after the staff have opened their submissions).

## 5. Checking (teacher and TAs)

1. The assignment page: the submissions and who has not submitted; open one submission read-only (snapshot, answers,
   frozen figures with **where from**).
2. **Marking:** A1 and A2 mark S1-S3's latest submissions (marks per question, comments, an overall comment); A1
   marks S3's first submission with **Mark this one anyway**. Expected: the totals count only questions with a
   maximum; the students see "Marks are not released yet". A2 presses **Release marks…**. Expected: S1-S3 get a notice
   (and an e-mail), see their marks; A1 changes one mark; the student is told.
3. **Marks sheet (CSV)** (filled from the marking: per question, total, marked by, which submission, late by),
   **Answers** (CSV: answers, versions, frozen values with run and SHA-256), **Download all (zip)**. Open each: names,
   roll numbers, late flags, marks and the frozen files are there.
4. Print one submission (open the snapshot → **Print / save as PDF**): the cover names the student.
5. A2 removes S4 from the class. Expected: S4's submissions stay in the course records; S4 can no longer open the
   class.
6. **Close the class**. Expected: no more joining; the students' illustrative projects come back.

## 6. Optional: the research study (administrator, a coordinator who is not T, A1 or A2)

Only with test documents, and switched off afterwards. Study → **New study**; **Add a document…**: a test "approval"
PDF with made-up particulars and a test information sheet; the wording. Admin → Classes → Research study → **Set…**:
the study, arm "PRAYOGA", **Switch on**. Expected: the students see the banner with both PDFs and the unticked choice;
the teacher and TAs see only that a study is on. One student ticks and unticks. **Switch off**: the banner goes.

## Findings sheet

| # | Step | Role | What happened / what was unclear | Screenshot | Severity (blocks / annoys / wording) |
|---|---|---|---|---|---|
| 1 |  |  |  |  |  |
| 2 |  |  |  |  |  |
| 3 |  |  |  |  |  |

Afterwards: the teacher collects the sheets; the findings go to support@prayoga-qp.in. Test accounts and the class
stay until the findings are fixed, then the administrator deletes the class (Admin → Classes → **Delete…**).

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
