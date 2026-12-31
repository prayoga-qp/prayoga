# Who may do what: projects, files and jobs (collaboration C1)

Every access decision about a project, its files and its jobs is made in `server/prayoga_server/access.py`. A user's
role in a project is **owner** (`projects.owner_id`), **editor** or **viewer** (`project_members`; migration 0007 gave
every existing project its owner row, 0008 added invitations).

| Action | Owner | Editor | Viewer | Admin (not a member) |
|---|---|---|---|---|
| view the project, its set-up, files, runs and results | yes | yes | yes | yes* |
| download files and results; the project's zip, recipes | yes | yes | yes | yes* |
| upload, change the saved set-up, start jobs | yes | yes | - | - |
| cancel a job | yes | the jobs they started | - | - (admin pages) |
| delete an input / a result | yes | the ones they uploaded / their jobs made | - | - |
| rename, delete the project, manage members, its stored keys | yes | - | - | - |

\* With `PRAYOGA_ADMIN_CAN_VIEW_PROJECTS=true` (the default): read-only, and every such view is written to the audit
log (`admin.view`, the project and the action). With `false` admins see users, plans, quotas and job status in the
admin pages only.

- Someone who is not a member gets **404** ("not found"), the same answer as for an id that does not exist; a member
  whose role does not allow the action gets 403 naming the role.
- A file or job without a project belongs to its owner alone.
- Jobs read the files of projects their starter may view (`access.job_may_read`); admin rights do not pass to jobs.
- Lists: a user's project list is their own projects and those shared with them (`access.visible_projects`); the run
  pickers (DFT runs for SKFitter, fits for NEGF, Wannier models) list the runs of those projects. `GET /jobs` stays
  the jobs the user started.

## Sharing a project

The user guide is [docs/guide/SHARING.md](guide/SHARING.md); this page is the reference.

| Request | Who | What |
|---|---|---|
| `GET /api/projects/{id}/members` | members | members (owner first) and pending invitations; e-mail addresses for the owner only |
| `POST /api/projects/{id}/members` `{who, role}` | owner | invite an **active** account by e-mail address or exact name as `editor` or `viewer`; it gets a notice |
| `GET /api/me/invitations`, `POST /api/me/invitations/{id}/accept` / `decline` | the invitee | an invitation gives no access until it is accepted; the owner gets a notice either way |
| `PATCH /api/projects/{id}/members/{user_id}` `{role}` | owner | editor <-> viewer |
| `DELETE /api/projects/{id}/members/{user_id}` | owner, or the member themselves | remove a member / withdraw an invitation, or leave |
| `POST /api/projects/{id}/transfer` `{user_id}` | owner | hand the project over to an active member; the old owner stays as editor |

Only accounts an admin has activated can be invited: registration is open and e-mail addresses are not verified, so an
address alone proves nothing. `GET /api/projects` gives each project's `my_role` (and `owner_name` for shared ones);
`GET /api/projects/{id}` gives `my_role` and `can` (action -> allowed) for the web. Every change is in the audit log.

### On the web

- **Projects** lists your own projects, then **Shared with me** (the owner and your role); invitations wait at the top
  with Accept / Decline.
- A project's page has **Share** (the owner: members and their e-mail addresses, invite by e-mail address or exact
  name as editor or viewer, change a role, remove, withdraw an invitation, **Make owner**) or **Members** (everyone
  else: the members, and **Leave this project**). The role is shown next to the project's name.
- What your role does not allow is not offered: a viewer sees a note, no upload area, no Rename / Delete, no Cancel,
  and the main Run buttons of the five modules are off with the reason; an editor cancels and deletes only their own
  jobs and files. The server checks every request in any case.
- The calculations list shows who started each job in a shared project.
- The page saves the set-up with its version. When someone else saved first, a notice says who and nothing more is
  saved from that page until it is reloaded (**Reload**).

## Classes and assignments (classes A1-A6)

Class rules are in `server/prayoga_server/classes.py`; the project rules above still decide every project, file and
job route (a class adds members and one rule, the block).

- **Teacher** is a site-wide permission an administrator gives (user page, or approving a request). **TA** and
  **Student** are roles in one class (`class_members`): the teacher adds TAs; students ask to join with the class's
  code and the teacher or a TA approves.
- **Assignment copies**: Start gives the student their own project (owner); the class's teacher and TAs are its viewer
  members; it cannot be shared (`manage_members` refused). **Snapshots** (Submit) are frozen: only view, download and
  export, for everyone; the teacher and TAs are viewers. A removed student keeps their copies as ordinary projects (the
  staff rows go); snapshots stay with the class.
- **The block**: illustrative projects, and every project that is a copy of one (`projects.example_id`, whoever owns
  it - own copies and copies shared with them), are hidden from a user who is an active student of a class that is not
  closed, or whose account has "Illustrative projects: closed" (the registration tick box "I'm joining PRAYOGA as a
  student in a course", or an admin). Hidden means 404 on every route and left out of every list, as for a stranger.
  A **grant** (per person and example, with a reason; made by the class's teacher or an admin) opens one example and
  the copies of it until withdrawn. Inviting a blocked person to such a copy is refused until a grant opens it; an
  older invitation cannot be accepted while hidden. Admins are never blocked.
- **Class pages**: members see what their role allows (`classes.ACTIONS`); an admin who is not a member may view the
  class read-only (`PRAYOGA_ADMIN_CAN_VIEW_PROJECTS`, logged as `admin.view class:<id>`), and may always grant and
  delete (with the number of submissions confirmed).
- **The study** (`api/study.py`): a student's consent choice is theirs alone; the class's teacher and TAs get it only
  after the coordinator's release (`classes.consent_released_at`). Only a user with the Study coordinator permission
  who is assigned to the class sees the choices and downloads the pseudonymised export and the key; admins assign
  but do not see them unless assigned.
- **Advanced resources** per class (admin): the students' assignment copies run with the Advanced plan's per-job
  limits (`examples.assignment_advanced`); account limits stay the user's.

## Plans, storage, stored keys and two editors (collaboration C3)

- **Jobs** count against the plan of whoever started them (jobs at once, jobs today, CPU hours), as before.
- **Storage** counts against the project's owner: every file in a project - an editor's upload, the results of an
  editor's job - is the owner's storage, under the owner's plan (number of files, total, retention; the expiry
  warnings go to the owner). The size of a single upload follows the uploader's plan. Handing a project over moves its
  storage with it. Files outside any project count for their owner.
- **Stored keys** (a DFT project's Materials Project key): set, removed and used by the owner only. Other members'
  structure searches in the project use the site's key, if there is one.
- **Two editors**: `GET /api/projects/{id}` gives `settings_version`; a `PATCH` with `settings` and the
  `settings_version` it was made on is refused with 409 when someone saved in between (the answer names them and gives
  the current version), so nobody overwrites another's set-up without seeing it. A `PATCH` without a version is saved
  as before (older pages). Migration 0009 keeps who saved last.
- A Properties recipe's next part is queued only while whoever started it may still run jobs in the project.

## Admin clean-up

The project routes give admins read-only access, so a user's projects and files are deleted from **Admin -> Users ->
a user -> Projects** (`GET /api/admin/users/{id}/projects`, `DELETE /api/admin/projects/{id}`,
`DELETE /api/admin/files/{id}`, each with an optional `reason`). The owner gets a notice with the reason; the audit log
keeps the owner, the name, the number of files and the reason (`admin.project_deleted`, `admin.file_deleted`). A
project is not deleted while one of its jobs is queued or running: cancel it under Running jobs first.

The user page also lists the user's jobs (`GET /api/admin/users/{id}/jobs`, active first) and what the audit log
records about them (`GET /api/admin/users/{id}/activity`: their own actions, administrators' actions on their account,
projects and files - `admin.view` included - and changes to their projects' members). All three are admin-only routes
(`admin` in the route walk).

## For developers

- A route that takes a project, file or job id uses `access.project_for` / `file_for` / `job_for(db, user, id,
  action)`, or `access.can(...)` where it answers its own 404. Do not compare owner ids.
- `server/tests/test_access_routes.py` keeps it so: every API route must be classified (public, self, admin, token,
  object) or the test fails; every "object" route is called by a user who is no member with another user's ids in
  each id field (path, query and a body made from the route's schema) and must answer neither 2xx nor 5xx; the
  permission matrix is checked through the API; and a static check fails on an `owner_id` comparison outside
  `access.py` unless it is listed with its reason (accounting in `quotas.py`, the user's own lists).
- `server/tests/test_access.py` checks the rules themselves and migration 0007 up and down.
- The route walk uses Alice's ids in consistent sets (an SKFitter project with DFT data, a model and a fit; a
  Properties project with a model, a calculation and a recipe run; a large upload under way; the hBN DFT run; an
  imported Wannier run), so most object GETs are shown to work for her and to answer 404 for Bob.
- `web/src/lib/runGates.test.ts`: every button that starts a job in a project must be off for a role that may not run
  jobs (`roleNote(useProjectAccess(), "run")`), or be listed there with the reason it needs no gate.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
