# Sharing a project

A project can be shared with other PRAYOGA users: they see it under **Projects → Shared with me** and work in it with
the role its owner gave them. Sharing is new in v1.0.

## Roles

| | Owner | Editor | Viewer |
| --- | --- | --- | --- |
| See the set-up, files, runs and results; download them and the project's zip | ✓ | ✓ | ✓ |
| Change the set-up, upload files, run calculations | ✓ | ✓ | |
| Cancel a calculation, delete a file | ✓ any | ✓ their own | |
| Rename or delete the project; invite, change roles, remove members; hand the project over | ✓ | | |
| Use the project's own Materials Project key (DFT) | ✓ | | |

What your role does not allow is not offered on the page: a viewer sees a note at the top, no upload area and no
Run buttons (pointing at a greyed-out button says why); an editor sees Cancel and the delete buttons only on their
own calculations and files.

## Sharing your project

1. Open the project and press **Share**.
2. Under **Invite**, type the other user's e-mail address (or their exact name, as it appears in PRAYOGA), choose
   **editor** or **viewer**, and press **Invite**. Only people who already have an active PRAYOGA account can be
   invited - if they have none yet, ask them to register first (and an administrator to activate the account).
3. They get a notice and find the invitation at the top of their **Projects** page. Until they accept, they cannot
   open the project; the dialog shows them as *invited* (**Withdraw** takes the invitation back).

In the same dialog the owner changes a member's role, removes a member, or uses **Make owner** to hand the project
over: the other member becomes the owner, and the old owner stays as an editor. Everyone concerned gets a notice.

## A project shared with you

- **Accept** or **Decline** the invitation on the Projects page; an accepted project opens at once and is listed under
  **Shared with me**, with its owner and your role.
- **Members** on the project's page lists who else works in it (names; only the owner sees e-mail addresses), and has
  **Leave this project**.
- The calculations list shows who started each calculation.

## Working together

- **Two people changing the set-up.** The page saves the set-up as you change it. If someone else saved the project's
  set-up since you opened the page, a notice says who: from then on that page does not save, so nobody's change is
  overwritten unseen. Press **Reload** to see their change, then make yours again.
- **Your plan and the owner's.** Calculations count against the plan of whoever starts them (calculations at once,
  per day, CPU hours). Files - your uploads and the results of your calculations - count against the **owner's**
  storage and are kept as long as the owner's plan keeps files. A refused upload says whose storage is full.
- **Stored keys** (a DFT project's Materials Project key) are the owner's: other members' structure searches use the
  site's key, if the site has one.

## What administrators see

Administrators can open any project read-only (each look is recorded in the audit log); a site may switch this off.
They do not change your projects; if a project or file has to be removed (for example when an account is closed),
they do it from the admin pages, and the owner gets a notice with the reason.

Technical reference: [docs/ACCESS.md](../ACCESS.md).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
