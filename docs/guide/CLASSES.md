# Classes and assignments

A **class** groups a teacher, their teaching assistants (TAs) and students for one course. The teacher hands out
**assignments** - a project to start from, questions (with marking guides) and a due date, made in the class or
brought in as a [course package](PACKAGES.md). Each student starts their own copy of the project, works in it like in
any project, answers the questions with figures, tables and numbers frozen from their own runs (**Freeze & Attach**),
and submits a read-only snapshot. Teacher and TAs see every copy and submission, **mark** each question, **release**
the marks to the students, and download the marks sheet, the answers and the submissions (CSV / zip). A class can
also take part in a **research study**, off by default and each student's own choice.

## Roles

| | Teacher | TA | Student |
| --- | --- | --- | --- |
| How | a group admin or site admin gives the Teacher role in a group | the teacher adds them | asks to join with the code; the teacher or a TA approves |
| Make the class, assignments; open / close; title, term, join code | ✓ | | |
| Approve or decline join requests; see the roster | ✓ | ✓ | |
| Add / remove TAs; remove a student; delete a student's submissions | ✓ | | |
| See every student's copy and submissions (read-only); download CSV / zip | ✓ | ✓ | |
| Open an illustrative project to one person (a grant) | ✓ | | |
| Start an assignment, work in the copy, submit | | | ✓ |

One person can be a teacher in one class, a TA in another and a student in a third.

Every class belongs to a **group**: an institute, lab or department. A teacher makes classes in the groups where they
have the Teacher role, and someone who teaches in several groups picks the group. A student approved into a class
becomes a student-only member of its group. That gives them no other rights there.

## Becoming a teacher

Tick **"I want to teach with PRAYOGA"** when you register, or later press **I want to teach** under **Classes** (or
in **My plan & usage**) and say what for. An administrator decides; you get a notice, and **Classes** then shows
**New class**.

## The teacher: a class

1. **Classes → New class**: title (e.g. "Nanoelectronics") and term ("Spring 2027"). It starts as a **draft**: only
   you and your TAs see it.
2. **Open** it when students may join. The class page shows the **join code** (e.g. `ABCD-EFGH`; no 0/O or 1/I/L, so
   it can be read out). **New code** replaces it (the old one stops working).
3. **People**: requests to join, with the student's roll number and note - **Approve** or **Decline**. Correct a
   roll number in the students' table with the pencil (**Save** / **Cancel**; the teacher and TAs; "saved" shows, and
   the change is logged). Add TAs by name or e-mail address: from two letters, matching accounts are suggested with
   their e-mail address (not those already in the class, nor its study coordinators). **Remove** takes a student out: their copies stay theirs as
   ordinary projects, their submissions stay with the class marked "student removed".
4. **Close the class** when the course is over: no more joining or starting, and its students see the illustrative
   projects again. **Open again** is possible.

## The teacher: an assignment

Assignments can also come from a course package, another class's or another site's: Assignments → **From a course
package…** ([Course packages](PACKAGES.md)). They arrive as drafts with their questions, marking guides and starting
projects; **Export as course package…** makes one of the class's assignments. A question's **marking guide** (the
expected answer and how to mark it) is shown to the teacher and TAs, also where they mark; students see it on their own
submission only if the assignment's **Show marking guides to students** says so (never by default, after the marks
are released, or always).

1. Prepare a project of your own with the starting files and set-up (inputs, no need for results).
2. Class page → **New assignment**: title, description, the project (the **template**), a due date (optional). It
   starts as a draft; **Preview as student** shows it as students will see it. **Open** it when students may start:
   they get a notice ("New assignment"), and 24 hours and one hour before the due date those who have not submitted
   get a reminder. Notices also go by e-mail when the server sends mail, unless a user turns that off under **My plan
   & usage → Notices**.
3. Students press **Start** and get their own copy of the template's files and set-up, without its results. Teacher
   and TAs see the copies read-only (**Assignment page**: copy, last calculation, submissions per student; "N of M
   submitted").
4. A submission is a frozen snapshot of the copy with its results, titled "<assignment> — <student> — submission n".
   After the due date it is marked **late** (not refused); a student may submit again, the latest counts. Moving the
   due date is listed on the assignment page; a submission judged against the earlier date says "on time (due date
   then: …)". Students get a notice when the due date of an open assignment changes.
5. **Downloads & settings → Download CSV / zip**: one row per submission (class, assignment, student, e-mail, time,
   late, note, number of files, removed or not); the zip adds each snapshot's files and calculations.

**Questions.** On the assignment page, **Add a question**: the text in Markdown with LaTeX between `$...$` (inline)
or `$$...$$` (display) - **Preview** shows it typeset -, what the answer should have (text, a number, a figure, a
table) and the marks (optional). Tick **must be frozen from a run** when numbers, figures and tables should come
from the student's own runs (Freeze & Attach) - a typed number then does not count. Move questions with ↑ ↓; a question that has answers cannot be deleted, only
changed. A change raises the question's version: students who have started are told, and each answer records the
version it was written against ("answered version 1 of 2" in the submission). **Answers** on a student's row shows
their answers so far.

**Marking.** Open a submission (the assignment page → the student's submission): under the answers, the teacher and
the TAs give each question its marks, out of the question's maximum, and a comment, plus an overall comment; **Save**
each, or **Save all** for every changed line at once (one log entry per change; if one line cannot be saved, none
is, and the message names the question). "Unsaved changes" shows until then, and leaving the page asks first. A question without a maximum takes a comment only - set one in the question (the editor says
so) to mark it. The total counts only the questions with a maximum. Mark the student's **latest** submission; an older
one shows "not the latest" and is marked only after **Mark this one anyway**. Marks stay with the submission they were
given on. Who marked each and when is kept, and every change is logged. Students see nothing until the marks are
released: **Release marks…** on the assignment page (the teacher or any TA, once; who and when are recorded). Then the
students whose submissions have marks see them and the comments on that submission's page and get a notice - and an
e-mail if they keep class e-mails on. Marks can still be changed; the student is told.

**Marks sheet.** **Marks sheet (CSV)** on the assignment page: one row per student, by roll number - status, the
marked submission (the latest one with marks, else the latest: time, number, late and **late by**, hours after the due
date it was judged against), a column per question with the marks given (headed with its maximum; "comment only"
without one), subtotal, penalty / bonus and reason to fill in, total, the overall comment, who marked, which submission
("latest", or "n of m (not the latest)"), and the snapshot's page. A late penalty is applied there, by hand; PRAYOGA
only flags late submissions.
**Answers & frozen values (CSV)**: each student's latest submission, one row per frozen output - the answer, the
question's version and the version answered, the frozen value or file with its run and SHA-256 - and per question the
number of freezes and removals and the minutes from the last freeze to the submission (for checking by hand, e.g.
identical values from different runs).

**Similar answers (from v1.0.1).** On the assignment page, the teacher and the TAs can **Run the check**: for each
question, the pairs of students whose free-text answers share phrases. It is a flag for you to review, never a verdict
or a penalty, and students never see it. The answers are compared as word 3-grams after removing Markdown and LaTeX
markup, numbers, the question's own text and phrases that 70 % or more of the answers use; very short answers are
skipped. A pair is **flagged** when its similarity (Jaccard: the share of their phrases in common) reaches the class's
T, or when "of the shorter" (how much of the shorter answer is in the other) reaches T_c - defaults 30 % and 70 %,
to be calibrated in the pilot; lightly paraphrased copying often scores 20-40 %. Every pair from 10 % up is listed,
the flagged ones first and marked, so you can also look below the flag. Per question the card says how many common
phrases were left out, and warns when they were a large part of the answers: if a large group copied from one source,
those phrases count as common and the check does not show it - read those answers directly. Identical frozen values
are only a note - the same calculation gives the same number. The latest submissions are compared by default; **All
submissions** includes earlier ones (a student is not compared with themselves). **Side by side** shows the two
answers with links to both snapshots, and **CSV** exports the list. The teacher sets T and T_c there; the 70 % cut for
common phrases is a site setting (`PRAYOGA_SIMILARITY_COMMON_SHARE`). Each run and export, with its settings, is in
the audit log. Tell students in the course policy, for example: *"Answers submitted on PRAYOGA may be compared with
each other by the course staff to support academic integrity; a similarity flag is reviewed by a person and is never
a verdict on its own."*

**Looking at students' work is recorded.** When a teacher or TA opens or downloads a student's copy or submission, or
reads their answers or frozen outputs, it goes to the audit log (once per ten minutes and kind of look). The student
sees the list under **Who has looked at my work**.

**Deleting.** Submissions are course records. You can delete an assignment or class only while it has no
submissions - otherwise close it. With submissions, deleting is for an administrator, who downloads them first and
confirms their number. **Delete submissions** on a student's row deletes that student's snapshots in this class
(you type their number).

## Illustrative projects in a course

While a student is in an open class, PRAYOGA's illustrative projects - and every copy of one, their own or shared with
them - are hidden from them, so the worked answers are not at hand. A student who registered with **"I'm joining
PRAYOGA as a student in a course"** has them closed for the account from the start, class or not; only an
administrator opens that again.

To open one illustrative project to one person (a TA preparing, a student's project work), use **Grant example…** on
their row (People, or the assignment's table), or **Open an illustrative project to…** under **Illustrative
projects**: choose the example and give a reason. The person gets a notice and sees the example and their copies of
it again, in every class, until the teacher who granted it (or an administrator) presses **Withdraw**. The tab lists
the **grants made in this class**, in force and withdrawn.

Sharing a copy of an illustrative project with a student who cannot see that example is refused until it is granted.

On an **education site**, illustrative projects are closed to everyone. A group's admins choose the ones open to the
group's members. A teacher can grant only from that subset of the class's group, so ask your group admin to add one.

## The student

1. **Classes → Join a class**: the code from your teacher, your roll number and a note (optional). You get a notice when
   you are approved. A new account that still waits for approval may ask too: the teacher's or a TA's approval then
   approves the account as well (a student, illustrative projects closed for the account; logged "approved by <teacher
   or TA> for <class>"), so no site admin is needed.
2. Your class card shows the next due date; **Home** lists what is due in the next seven days. On the class page each
   assignment says "due in N days", "due today" or "overdue", and when you submitted.
3. **Start** opens your own copy. Work in it as in any project; the teacher and the TAs can look at it.
4. **Answer the questions** on the assignment page, or beside your work: **Questions** at the top of your copy opens
   them in a side panel. Answers are saved as you type (Markdown, LaTeX between `$...$`; **Preview**). **Earlier
   versions** shows the last few saved states and can bring one back. "question changed" means the teacher changed
   the question after you last saved.
   A **number** answer has a value box (checked as a number, e.g. `32.3` or `-1.2e-3`) and a unit box; words and
   LaTeX go in the explanation below them. A typed number counts as an answer unless the teacher asked for a frozen one.

   **Freeze & Attach** fixes a figure, a table or a number from one of your finished runs to an answer, in two ways:
   - **where you look**: in your copy, each plot has **Freeze & attach ▾** (choose the question) - it is drawn again on
     the server from the run's stored results as you see it (zoom, series shown), PNG and SVG; each value and table
     cell has a small ❄. A note "Attached to Question n" offers **Undo**. This works on the results of Properties,
     SKFitter (the fit, its spin-resolved bands or ⟨σz⟩, the RMSE), NEGF Transport and DFT (the band plot, plain or
     coloured by a single orbital; the density of states per element; the ⟨σz⟩ spin texture). A band structure keeps
     its colouring (Weights of a group, ⟨σz⟩) and the bands chosen under **Bands shown**; a plot that cannot be
     redrawn as shown (e.g. blended orbital colours) says so where the menu would be;
   - **Freeze & Attach…** under an answer: choose the run, then a figure (previews of the run's figures, drawn on the
     server if the run had none), a value (named, with units; versions and timings under "Parameters (advanced)"), a
     value from a table (choose the table, then click the cell - the row's k-point label is kept), or a table file. PRAYOGA keeps an unchangeable copy with where it came
   from (the run's id, parameters and times, the file's SHA-256 - **where from** shows it), so later runs or changes
   to the project do not alter it. To use a later run, freeze that one and **Remove** the old one; a submission keeps
   what it was submitted with. If you save your set-up again or a newer run of the same calculation finishes after a
   freeze, a yellow note says the frozen output may be out of date: re-freeze if your answer should use the new result.
5. **Submit** (on the assignment page) freezes a read-only snapshot with your results and a note. Wait until your
   calculations have finished. Questions without an answer are listed before you confirm. You can submit again; the
   latest counts. Your submissions show "Submitted by you · time · submission n of m · on time / late", your answers
   as submitted, and the calculations you ran until then. **Print / save as PDF** prints the submission without the menus and the workspace: a
   cover with the student's name and roll number (also when the student prints it), the class, the assignment,
   submission n of m, when, due and on time / late, and the note; then the answers, frozen outputs and runs, from the
   first page on.

## The research study

A class can be part of a research study. It is **off by default**: a class runs normally without it, and its students
see nothing about a study. Taking part is each student's own choice and has no effect on grades.

- **Switching it on** (an administrator, or the class's study coordinator; the teacher can only **Ask for a research
  study in this class…** on the class page, which tells the administrators and the coordinator) needs:
  - a **study** under **Study** with the ethics committee's **approval** (PDF, with the committee, the approval
    number, valid from / until, the principal investigator and the institution), the **participant information
    sheet** (PDF) and the **consent wording** word for word as approved;
  - the class's **arm** label (e.g. "PRAYOGA" or "comparison": one study can span several classes, also of other
    institutions on the server);
  - a **study coordinator** assigned to the class who is independent of grading - never its teacher or one of its
    TAs; PRAYOGA refuses that, and refuses making the coordinator a TA.
- **Students** then see a **Research study** box on their class page: the information sheet and the approval (PDF),
  the approval's number and validity, the wording and an unticked box. Tick it to take part; untick it to withdraw,
  at any time.
- **Paused**: after the approval's "valid until", the study pauses in its classes until a renewal is added (Study →
  the study → **Add a document… → Renewal**): no new consent and no export; students can still withdraw.
- **Teacher and TAs** see that the study is on, but nothing about the choices - not who, not how many - until the
  study coordinator releases them for the class after final grades. Then the students' table shows "in the study" /
  "not in the study".
- **The study coordinator** finds the class under **Study**: the study, arm and switch, each student's choice and
  pseudonym, **Release to the teacher…** (after final grades; cannot be taken back), **Export (pseudonymised)** - the
  agreeing students' submissions, answers, frozen outputs, runs and times with the study and the arm, without names,
  e-mail addresses or roll numbers - and the **Key** (pseudonym → student), kept apart. The study's own **Export**
  covers all the classes you coordinate in it, or one arm. Switching the study off keeps the choices made as records.
- **Coordinators** are added by an administrator on the study (**Study → the study → Coordinators → Add**, by name or
  e-mail address, with suggestions that leave out the teachers and TAs of the study's classes): they coordinate every
  class of the study, get the Study coordinator permission with it, and a notice that opens the study. Removing one
  asks first and tells them. Two studies cannot have the same name.
  A coordinator can also be assigned to one class (Admin → Classes). Never a teacher or TA of a class they coordinate.
- **Pause / Resume** (the study, or Admin → Studies) pauses it in all its classes as an expired approval does.
- **A wrong document**: **Replace…** (the new PDF; the old one is withdrawn) or **Withdraw…** with a reason. Withdrawn
  documents stay in the study's record, marked, for administrators and coordinators; students no longer see them.
- **Switch on** lists what is still missing (approval, information sheet, wording, arm, coordinator) instead of
  switching on.
- A class whose students chose under the per-class consent of the first version (before studies) has its own study,
  "<class> study (from before 0019)", made by the upgrade. The class stays with it - the choices are records of that
  study: complete that study and switch it on there, or leave it off and run a new study in a new class.
- Documents are kept with the class records and are never deleted. The switch, pausing, the documents, the wording,
  the coordinators, every choice, request, release and download are recorded.

## Notices

Each notice has a button to where you act: the class (approved, a request to join), the assignment (a new due date),
the illustrative project (a grant), your projects (an invitation - **Accept** / **Decline** right in the notice).

## Administrators

Teacher and Study coordinator permissions, the account switch "Illustrative projects: open / closed", grants outside
a class, Admin → Classes (every class, storage, Advanced resources, study coordinators, "Download all, then delete"):
see [ADMIN](ADMIN.md#classes).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
