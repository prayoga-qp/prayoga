# Trying the DFT module: a guide for test users

Thank you for trying the DFT module of PRAYOGA. It runs Quantum ESPRESSO band structures on the server, from a
structure file or a database entry. You don't need to know Quantum ESPRESSO's input files. This guide takes about an
hour, most of it spent waiting for runs.

**What you need:** an account on the site with the Advanced plan (the team sets this up). You have 20 hours of
Quantum ESPRESSO time a month. The page shows how much is left, under **Run**.

**How to tell us what you find:** the **Send feedback** button on the DFT page. Say what you did, what you expected
and what happened. The page and the run on screen are sent with your message. Short notes are welcome; so are
"this was confusing" and "this was nice".

## 1. A first run (about 15 minutes)

1. **Projects → New project**. Choose the kind **DFT (Quantum ESPRESSO)** and give it a name.
2. **1. The recipe → Ready-made → Monolayer hBN.** Look at the settings, the **Structure** tab (the cell in 3D) and
   the **Checks** tab: no errors, plus the size and an estimated time.
3. Tick **Density of states**.
4. **Run Quantum ESPRESSO.** The job waits in the queue, then shows its progress.
5. When it is done:
   - Look at the **Band structure** (colour by orbital), the **Density of states** (per element, per orbital) and
     the **Lattice structure**.
   - The summary shows the gap (direct or not) and the time.
   - **Download the run** gives the inputs, outputs, recipe and provenance record.

## 2. Your own material (about 30 minutes)

1. A new DFT project. Under **1. The recipe**, choose **Structure file** (a CIF or POSCAR of a material you know), or
   **Database** (search the COD or an OPTIMADE provider by formula, then **Use** an entry).
2. **2. Pseudopotentials**: choose a protocol. **Fast** is good for a first look. Check that every species has a
   file (★ = recommended).
3. If your material is magnetic, use the **Magnetism** tab (moments, or **Find the magnetic orders**). If it needs U,
   use **DFT+U** (the suggested U; for an oxide with strongly covalent metal-oxygen bonds, an inter-site V too, in the
   **Inter-site V** table, with values from a paper or hp.x - write where they come from). If you want spin-orbit
   coupling, choose **Spin: soc**.
4. Read the **Checks**: errors stop a run, and warnings say what may be off. Then **Run**.
5. Compare the result with what you know of this material (gap, metal or not, moments). Tell us if it differs.

## 3. Runs and comparing (about 15 minutes)

1. In the same project, change one setting (for example the protocol **Precise**, or the cutoffs) and run again.
2. Under **Runs of this project**:
   - Tick both runs → **Compare**: the bands overlaid and the settings that differ.
   - **Show** brings an older run back.
   - **Duplicate** starts a new recipe from a run.
   - **Provenance** downloads what was run, and with what files.
3. Optional: **Use in SKFitter →** makes a tight-binding fit project from the run.

## What we would like to hear

- Anything that stopped you, or that you could not find.
- Results that look wrong to you, with the material and the run (the button sends the run).
- Messages on the page that were unclear.
- What you would need next: relaxation, convergence tests, other properties or codes.

The trial's hours are limited, so please keep runs small where you can.

---

<img src="../web/public/about/logo-nqm.png" alt="National Quantum Mission logo" height="40"> *Supported by the Quantum Materials and Devices Hub, National Quantum Mission, DST, Govt of India*
