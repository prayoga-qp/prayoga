# Administering PRAYOGA

The **Admin** page (left menu, for administrators only) runs the site: who may compute and how much, the requests for
more, the jobs on the queue, the illustrative projects and parameter sets offered, the structure databases, feedback,
the nightly clean-up and the audit log. Every change made here is written to the audit log with who made it.

Setting up a server (Docker, Keycloak, storage, e-mail) is in `docs/PILOT_GUIDE.md`; the plans' limits and the
retention rules in more detail are in `docs/WEB_PLATFORM.md`; who may do what in a shared project, administrators
included, is in `docs/ACCESS.md` (users' side: `docs/guide/SHARING.md`).

## The site type

The badge at the top of the Admin page shows the site's type, set by `PRAYOGA_SITE`:
- **Research:** no classes, studies or marking, so the Classes and Studies tabs and the Teacher and Study
  coordinator permissions are not there.
- **Education:** every new account is a student.
- **Research and education:** both.

Choosing it and switching between types: [Installing](INSTALL.md), "Choosing a site type".

## Groups

A group is an institute, lab or department. Its group admins look after its members and their roles.

- **Making groups** (site admins): **Admin → Groups → New group** takes a name, a kind (institute, lab or
  department), e-mail domains and whether joining needs approval. **Edit…** changes them.
- **A group's page** (**Admin → Groups → Open**, for its group admins and the site admins):
  - who is waiting to join, with **Approve** and **Decline**. On a site where new accounts wait for approval
    (`PRAYOGA_REQUIRE_APPROVAL=true`), a new account that asks to join a group (or joins by its e-mail domain) is
    marked "New account": the group admin's **Approve** approves the account too - one approval, logged as
    "approved by <group admin> for <group>". The same holds for a class: the teacher's or a TA's approval of a pending
    account's join request approves the account. Accounts that join nothing wait for a site admin, as before;
  - the members, with their Teacher and Study coordinator switches; only site admins switch Group admin;
  - **Make student-only** or **Make a full member**, and **Remove**;
  - **Add someone**, as a full or student-only member;
  - the group's classes and studies.
- **The user's page** shows a **Groups** line: each group with the user's roles in it. A site admin, or that group's
  admin, removes the user from a group (×) or adds them to one. When the user is in several groups, **Roles in**
  chooses the group that the Teacher and Study coordinator switches act in. The **Classes** tab lists the classes they
  teach or assist, with role, group, status, students, assignments, last activity and Open. The **Studies** tab lists
  the studies they coordinate, with group, classes, approval, consents and Open. Every tab is linkable
  (`/admin/users/<id>?tab=classes`; the Admin page too: `/admin?tab=groups`).
- **Joining:**
  - people ask to join a group;
  - accounts whose e-mail domain is one of a group's domains join it at their first login;
  - both wait for a group admin unless the group needs no approval;
  - a student approved into a class becomes a **student-only** member of the class's group, with no other rights
    there;
  - a group admin can also add people directly.
- **Roles in a group:**
  - Teacher makes classes in the group, and Study coordinator coordinates its studies. Group admins and site admins
    give them;
  - only site admins appoint group admins;
  - giving a role makes a student-only member a full member, and making someone student-only takes their roles away;
  - on the user's page the Teacher and Study coordinator switches act in the user's group. If the user is in several
    groups, the request names one.
- **Classes and studies belong to a group.** A teacher in several groups chooses the group when making a class.
- Every change is in the audit log, marked with its group.

### What a group admin can do

A group admin uses the Admin page within their groups only. Outside them, users, classes and studies answer "not
found". Their Admin page has Users, Teacher requests, Classes, Studies, Groups and Reports (the usage report and the
audit log), and a badge naming their groups. A user's page shows them Activity, Grants, Grants made, Classes and
Studies, but no plan, limits, projects or jobs.

- **Users:**
  - they see their groups' members, students included;
  - they approve or suspend those accounts;
  - they give or take Teacher and Study coordinator in their groups;
  - they see grants and activity, but only the log entries of their groups.
- **Teacher requests** made in their groups.
- **Classes of their groups:** a read-only look (logged, as a site admin's is), the downloads, and removing a TA.
- **Studies of their groups:** they see them, pause and resume them, and choose their coordinators and the class
  coordinators. Changing a study's wording or documents and exporting its data stay with its coordinators and the
  site admins.
- **Reports:** the usage report and audit log of their groups.

Plans, limits, site roles, illustrative projects, running jobs, other people's projects, clean-up, parameter sets,
structure databases and feedback stay with the site admins.

### Plans per group

The site keeps its plans, Base and Advanced. A group's page has a **Plans** tab.

- **Group values:** the group's admins set its members' values of the platform's limits (CPU-hours per month,
  storage, jobs per day, running jobs, projects, files), for each plan. Blank keeps the site's value. A group can
  always lower a value, and can raise it only up to the cap, which is never below the site plan's own value.
- **Cap (site admins):** the **Cap** column of the same table, the most the group may give a member for each limit;
  blank means the site plan's own value. Group admins see it read-only; above it, their save is refused with "ask a
  site admin to raise the cap". When a site admin enters a value above the cap, Save offers "Raise the cap to … too"
  and saves both together.
- **Below the table (site admins):**
  - the group's **pool**: caps on the total CPU-hours this month, storage and jobs per day of the group;
  - whether the group's admins may give its classes **Advanced resources** (Admin → Classes).
- **Which values apply:**
  - someone in several groups gets the most generous, compared on CPU-hours first, then storage, jobs, running jobs,
    projects and files;
  - a site admin's limits for one person (Plan & limits on the user page) win over everything;
  - people in no group keep the site's values.
- **The pool:** usage counts against the pool of the group whose values apply. The work in a student's assignment
  copy counts against the class's group. When a pool is full, new jobs or uploads are refused with the group's name.
- **My plan & usage** names the group and shows its pool.
- Every change is logged with the group.

### Illustrative projects on an education site

On an education site (`PRAYOGA_SITE=edu`), illustrative projects are closed to everyone except site admins.

- **Choosing them:** a group's admins pick the ones open to its members on the group page's **Illustrative
  projects** tab. Each change is logged.
- **Who sees them:** members see the subset of each group they belong to. Students in an open class still have them
  hidden, as on any site, unless their teacher grants one.
- **Grants:** teachers can grant only from the subset of the class's group. Site admins can still grant any.
- The note on the home page says why projects are hidden. With no subset yet, it says "ask your group admin".

### TAs from another group

A teacher may add a TA who is not in the class's group, for example a co-teacher at another institute.

- The TA reaches that class only, with no membership or rights in its group.
- The class's People tab marks them "outside the group".
- The class group's admins can see and remove them.
- Adding or removing them is logged in the class's group and in the TA's own groups.

## Who is an administrator

- Accounts whose e-mail is in `PRAYOGA_BOOTSTRAP_ADMINS` are administrators from their first sign-in (the first
  set-up).
- So is anyone with the Keycloak role `prayoga-admin` (`PRAYOGA_ADMIN_ROLE`).
- An administrator can make anyone else one: **Users** → the user → **Role: Administrator**.

You cannot remove your own administrator role or disable your own account; ask another administrator.

## Users

The table lists every account, newest first, with:

- the plan (a **+N** next to it is the number of the user's personal limits, which differ from the plan; hover it);
- the status, the role, the storage and files, the CPU time this month and the last sign-in.

Search by e-mail, name, organisation or country, or show only one status (waiting for approval, active, disabled).
Click a user (or their name) to open **their page**, `/admin/users/<id>`: a link you can keep or send to another
administrator.

### The user's page

At the top: name, e-mail, organisation and country, when they joined and last signed in; plan, status and role;
storage, files, CPU time this month, projects and running jobs. The account actions are here too:

| Action | What it does |
| --- | --- |
| **Approve** (waiting for approval) | makes the account active at once and tells the user in the app |
| **Suspend** (active) / **Reactivate** (disabled) | at once. A disabled account cannot use the site at all (told to contact support) |
| **Plan** | the limits the user starts from (see *Plans*) |
| **Site role** | **User** or **Site admin** (everything on the Admin page). A group admin is a role in a group, given on the group's page or under *Groups* here; the old site role "group lead" was retired (migration 0024) |
| **Teacher** | may make classes and assignments (see the Classes guide) |
| **Study coordinator** | collects the education study's consent in the classes you assign them to (Admin → Classes), releases it to the teacher after final grades, exports the agreeing students' data pseudonymised (see the Classes guide). Give it to the independent person named in the study: PRAYOGA refuses assigning a class's teacher or one of its TAs as its coordinator, and adding the coordinator as a TA. Logged |
| **Illustrative projects: open / closed** | closed hides the illustrative projects and the user's copies of them, as a class does for its students, until it is opened here. Pre-set by the registration tick box "I'm joining PRAYOGA as a student in a course" (the page says so); also in the approval dialog of **Access requests**. Grants still open single examples. Changes are logged and the user is told |

**New accounts wait for approval** on a server: `PRAYOGA_REQUIRE_APPROVAL` is true unless it is set otherwise
(`deploy/.env.example` sets it true as well). The local Docker stack sets it false, so accounts there are active at
once. An account waiting for approval can sign in and look around, but cannot upload or run anything, and cannot be
invited to other users' projects. Plan and role, like the limits below, are saved with **Save changes** (top right), one
button for the whole page; the page says when there are unsaved changes.

The tabs (each has its own link, `?tab=projects` and so on):

**Plan & limits.** The user's personal limits, grouped by module: DFT; Tight Binding: SKFitter; Tight Binding:
Wannier functions; Properties; NEGF Transport; and storage and jobs. Groups with personal limits open first and show
how many. In each row:

- **Plan (…)** uses the plan's value (shown in brackets);
- a value set here applies to this user only, and the row shows *plan: … → this user: …*.

**Projects.** The projects the user owns and those shared with them:

| Column | What |
| --- | --- |
| Name, Product | the project and its module |
| Files | how many, and their size |
| Owner / shared | *owner*, or the user's role in someone else's project (*editor in Bob's*) |
| Shared with | people besides the owner who are members or invited |
| Changed | the last change |

Click a column to sort by it (again for the other direction); the search box filters by name, module or owner. Per
project:

- **Open**: the project read-only, as its members see it. Each view is written to the audit log (`admin.view`), and
  shows in the owner's Activity.
- **Files**: its files, each with **Delete**.
- **Delete** (the user's own projects only): asks for a reason, which the owner is told. A project with a queued or
  running job is refused until the job is cancelled.

Storage of a shared project counts against its owner, so a user over their storage may be the owner of a project
others upload to: the Files and Shared with columns show it.

**Jobs.** The user's queued and running jobs first, then the recent ones: the calculation, status, project, start and
CPU time. **Cancel** stops a running one (the user sees *cancelled*).

**Activity.** What the audit log records about the user, newest first:

- what they did (sign-up, jobs, invitations they sent or accepted);
- what administrators did to their account, projects and files, including opening their projects;
- changes to their projects' members.

**Grants.** The illustrative projects opened to the user (by a class's teacher or an administrator): example, reason,
class, in force / withdrawn, who granted and withdrew it and when; Withdraw; and a grant outside any class.

**Grants made.** The other side, for a teacher (or any user who granted): recipient, example, reason, class, status,
granted and withdrawn - in force first, with Withdraw.

With `PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=false` (the default is `true`) administrators cannot open users' projects or list
their files; the user page still lists the projects (with the number and size of their files), jobs and activity,
and Delete still works.

## Course packages

Site admins keep the **site library** of course packages, and a group's admins its **group library**
([Course packages](PACKAGES.md)): add (upload) and delete packages there. Teachers use them in their classes as
drafts. Adding, downloading, using and deleting a package are in the audit log (`package.*`).

## Classes

**Admin → Classes** lists every class on the site: teacher, term, status, students, assignments, submissions, the
storage its deletion frees (the submitted snapshots' files - students' working copies stay theirs), created and closed
dates, and the last activity (a submission, a join, an assignment change, a calculation in a student's copy). Click a
heading to sort (headings that name several things - Class / Teacher / Term, the counts, the dates - sort by each);
search by title, term or teacher; filter by status. The table fits a laptop screen without scrolling sideways.

Per class:

- **Open** shows the class read-only (with `PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=true`); each look is in the audit log.
- **CSV** / **zip**: the submissions (the zip has every snapshot's files and calculations).
- **Advanced** (switch): the students' assignment copies in this class run with the Advanced plan's per-job resources,
  as copies of an illustrative project with "Advanced plan" do (DFT included); their account limits (QE hours per
  month, storage) stay their own. Submitted snapshots are read-only and get nothing. The teacher is told; logged as
  `admin.class_updated`.
- **Delete…**: a class without submissions goes at once; with submissions the dialog offers the downloads first and
  asks for the number of submissions. Its snapshots are deleted; students' copies stay theirs as ordinary projects.

**Study coordinators**: the column lists the class's coordinators; choose from the users with the Study coordinator
permission (the list saves at once, is logged, and the coordinator is told). The last coordinator of a class with the
research study on cannot be removed until the study is switched off.

**Research study**: "Off", or "On, arm …"; "Requested by the teacher" when the teacher asked for it.
**Change study…** chooses the study and the arm and switches it on or off. On needs the study's approval valid today, its information sheet, the
approved wording, an arm and an independent coordinator; the refusal lists what is missing. The studies themselves
(documents, wording) are under **Study** in the menu (administrators and study coordinators).

## Studies

Every research study: its institution, the approval's number and committee, its validity (approval valid, paused,
approval expired, no approval yet) with the dates, the PI, its classes with their arms (and which are on), its
coordinators (of the study and of single classes), consents given and withdrawn, and its documents (withdrawn ones
counted apart). **Open** shows the whole study (coordinators - **Add** by e-mail address or exact name gives the Study
coordinator permission too -, documents with **Replace…** / **Withdraw…**, the wording); **Add document…**; **Export**
(pseudonymised, all its classes; only while the approval is valid and the study is not paused); **Pause** / **Resume**.
Everything is logged.

**Making space after grades are final:** "Closed more than N months ago" lists the classes closed before then (the
date a class was last closed; classes closed before this version get it from the audit log). Tick the classes (only
closed ones can be ticked) and press **Download all, then delete**: the dialog shows the submissions and the storage
freed, and asks for the total number of submissions. Then, class by class, the browser downloads the class's zip and
only after that deletes the class; a class whose download fails is kept and marked. Every download and deletion is in
the audit log. Keep the zips as long as your institution keeps course records.

## Access requests

When a user meets a limit (a larger fit, a longer job, a module their plan does not include), the message offers
**Request access**, with a note. Open requests are listed here (badge on the tab); **Decide** shows the request,
lets you grant the value asked for or another, and add a note to the user.

- **Approve** sets a personal limit for that user (their page, *Plan & limits*), so it outlasts plan changes.
- **Reject** keeps their limits as they are.

Either way, the user is told, with your note. Old requests stay listed under *Approved*, *Rejected* or *All*.

## Plans

One column per plan, one row per limit, and the number of users on each plan. The site starts with **Base** (the
default for new accounts, `PRAYOGA_DEFAULT_PLAN`) and **Advanced**.

- **Edit** changes a plan's name and limits. A change applies at once to everyone on the plan; personal limits stay.
- **New plan** copies an existing plan under a new name and key (lower-case letters, digits, `-`, `_`), e.g. a plan
  for a partner institute.
- A plan you created can be deleted once nobody is on it; Base and Advanced cannot.

A new module's limits are added to every plan automatically, with that module's own defaults.

DFT phonons ([DFT](DFT.md#4-phonons)) have three limits: **DFT: phonons** (on in Advanced, off in Base), and for
finite displacements **atoms in the supercell** (128 in Advanced) and **displaced supercells** (24 in Advanced) - the
largest supercell and the most SCFs of one run. They came with v1.0.0 and were added to every plan with these
defaults; plans you created have them off (0) until you set them.

## Running jobs

Every queued and running job on the site: the calculation, the user's id, status, queue, progress and when it was
submitted. **Cancel** stops one (the user sees *cancelled*). The list refreshes every 5 seconds. One user's jobs are
also on their page (*Jobs*).

## Parameter sets

The published tight-binding parameters that **Tight Binding: SKFitter** fits can start from: the DFTB.org
Slater-Koster tables, NIST atomic reference data, Harrison's universal formulas and NRL parameter files. For each set
you can:

- look at its on-site energies, or a pair's integrals at a distance;
- import source files (Slater-Koster `.skf` files or a `.zip` of them, the NIST table, NRL files): they are checked
  and converted (units, signs) before anything changes;
- edit values, change the description, licence and *Please cite* text shown to users, or switch the set off in the fit
  set-up;
- restore an earlier version, or go back to the shipped one.

Every change keeps the previous version in the history.

## Illustrative projects

For each illustrative project of each module:

- **Access**: **All users** (the default) or **Selected users** (pick them by name or e-mail). Users who are not
  listed no longer see it; a copy they already opened stays theirs.
- **Allow Advanced plan**: its copies run with the Advanced plan's resources for that project's calculations, without
  changing the user's own plan or account quotas (projects, storage, jobs per day, compute budget). Some examples
  (EuMn₂Bi₂, for instance) need this on a Base plan.

The row also shows how many users have opened it. **Save** applies, **Reset** undoes unsaved changes.

## Structure databases

The DFT module's structure search: the COD, OPTIMADE providers and the Materials Project.

- **Materials Project**: set the site's API key here. It is checked with the Materials Project, stored encrypted and
  never shown again, only its last characters. With it, every DFT project can search the Materials Project. Without
  it, users can search only with their own key, per project.
- Which databases and OPTIMADE providers are offered is set on the server (`PRAYOGA_STRUCTURE_DATABASES`,
  `PRAYOGA_OPTIMADE_PROVIDERS`); the tab shows the current choice.

## Feedback

What users sent with **Send feedback**, newest first, filtered by status (new, read, done) and module, with the page,
project or run it came from. **Mark read** / done, and keep a note for the other administrators.

## Clean-up & reports

- **Clean-up** runs every night at 02:00 IST:
  - it deletes files older than their owner's plan keeps them, telling owners 7 days ahead;
  - it removes uploads that were started but never finished;
  - it marks jobs of a stopped worker as failed.

  **Check** lists what it would delete now, without changing anything. **Run now** runs it at once.
- **Usage report (CSV)**: one row per user: plan, status, role, projects, files, storage, jobs today, CPU hours
  this month, sign-up and last sign-in, organisation and country (for reports to the funder or a partner).
- **Audit log (latest 200)**: who did what and when, for example:
  - sign-ups;
  - plan, limit and account changes;
  - access decisions;
  - administrators opening users' projects (`admin.view`) and deleting projects or files, with the reason;
  - project invitations, roles and hand-overs;
  - cancelled jobs;
  - changes to parameter sets and illustrative projects;
  - the Materials Project key.

  *Who* is a user id (*system* for the nightly jobs). One user's entries are on their page (*Activity*).

## Checking the stack (on the server)

Not in the web page: on the server (or your own computer), from the repository folder, `tools/stack_check.py` reports
on the running containers in one list of OK / WARN / FAIL lines. Run it **before and after an upgrade** (before the
backup, and after `up -d`):

```
python tools/stack_check.py --compose "docker compose -f deploy/docker-compose.yml --env-file deploy/.env" --json stack-before.json
python tools/stack_check.py                       # the local stack (deploy/docker-compose.local.yml)
```

| Section | Checks |
| --- | --- |
| versions | every container on the image its tag names now; PRAYOGA and SKFitter the same everywhere (`tools/stack_versions.py`) |
| limits | each container's memory and CPUs against `deploy/.env` (`WORKER_MEMORY`, `QE_MEMORY`, `QE_SMALL_MEMORY`, `QE_CPUS`); WARN for a job worker without a memory limit, a container still on an old limit (recreate it), or job workers' limits together above Docker's memory minus 5 GB ([INSTALL](INSTALL.md#memory-profiles)) |
| worker | `WB_THREADS` x `WORKER_CONCURRENCY` against the worker's CPUs; the BLAS / OpenMP threads |
| qe | QE processes, the small queue (WARN when `QE_SMALL_MINUTES` sends runs to a small worker that does not run - a server has none: set `PRAYOGA_QE_SMALL_MINUTES=0`), natx against the image's `qe-limits.json` (FAIL when they differ), pw.x, ph.x, q2r.x, matdyn.x, wannier90.x, postw90.x, phonopy and symfc |
| docker | Docker's CPUs and memory (`docker info`) |
| live_check | `python -m prayoga_server.live_check` in the api container, as it prints (site type, migration, approval, mail, beat, Keycloak, classes) |

It exits 1 when a line is FAIL (live_check's included). `--json <file>` also writes the report as JSON, to compare
before and after. It changes nothing; it needs only Python and the docker CLI.

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
