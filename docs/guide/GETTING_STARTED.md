# Getting started

PRAYOGA runs quantum-materials calculations in the browser: DFT band structures, tight-binding models from them,
their properties and devices made of them. This page is the first hour: signing in, what your plan includes, the
modules, a first illustrative project, and where results and downloads are.

## Signing in

**Sign in** on the home page (prayoga-qp.in, or your institute's PRAYOGA) opens the sign-in page; a new user registers
there with their e-mail address. At registration:

- **I'm joining PRAYOGA as a student in a course** - tick it if a teacher gave you a class code;
- **I want to teach with PRAYOGA** - asks an administrator for the Teacher role ([Classes](CLASSES.md)).

A new account may wait for an administrator's approval. Until then you can look around; calculations start once it is
approved. Your name at the top right opens **My plan & usage**, **Notices**, the password and sign-in settings and
**Log out**.

## Your plan

**My plan & usage** (in the menu under *Help*) shows *What my plan includes* - the plan (**Base** or **Advanced**; a
group may have its own values of them), its limits (projects, storage, jobs per day, CPU-hours per month, model sizes)
and how much you have used - your requests (*My requests*) and your **Notices**. When something is above your plan,
the page says "Not included in your plan" with **Request access**: an administrator decides.

## The modules

The menu lists the modules in the order of the workflow, each with its own home page, projects and illustrative
projects:

| Module | Does | Guide |
| --- | --- | --- |
| **DFT** | Quantum ESPRESSO on the server: bands, DOS, relaxation, phonons (DFPT and finite displacements) | [DFT](DFT.md) |
| **Tight Binding** | tight-binding models from DFT bands: Slater-Koster fits, or Wannier functions | [SKFitter](SKFITTER.md), [Wannier functions](WANNIER.md) |
| **Properties** | what a model gives: bands, Berry curvature, Chern numbers, Hall conductivities, transport | [Properties](PROPERTIES.md) |
| **NEGF Transport** | devices made of a model: transmission, currents, gates, magnetism | [NEGF](NEGF.md) |

Each step hands its result to the next: a DFT run's **Use in SKFitter** or **Wannierise this run**, a model's
**Continue in Properties** or **Use in NEGF Transport**. Each step can also be written as a recipe
([Recipe formats](RECIPES.md)), which makes a project reproducible.

## A first illustrative project

Every module has **Illustrative projects**: worked examples with their data in place, their set-up filled in and a
guide (what makes it work, references). A good first one is **Graphene-on-hBN** (*Tight Binding → Illustrative
projects*):

1. **Open as my project**: a copy in your projects, with the DFT files already chosen (copies of illustrative projects
   do not count against your plan's number of projects).
2. Follow the hint at each step: *Read the DFT data*, then *Run fit*.
3. *Next: export & properties*, then **Continue in Properties →**: the Berry curvature of the small gap, with its
   calculations set up.

**Try this** under a project's guide opens a variation (another setting, another option) as a project of its own.

## Where results and downloads are

- **All projects** and each module's home page list your projects; a project's page shows its steps, its files and
  its calculations.
- **Jobs** lists your calculations, running or finished, with their progress and messages; a project's step shows
  its own.
- Results have **Download data (.zip)** (the numbers and files) and **Download figures (.zip)** (each plot as PNG and
  SVG, with a footer saying where it came from); plots and tables have their own *Plot* / *Data* downloads.
- A project's page has **Download as zip** (the whole project) and **Share** (other users as viewers or editors:
  [Sharing](SHARING.md)).

## More

- This **Manual** (in the menu under *Help*) and **References** (what to cite).
- Teaching: [Classes and assignments](CLASSES.md), [Course packages](PACKAGES.md).
- Questions: **Support** at the foot of the menu (support@prayoga-qp.in).

---

<img src="../../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
