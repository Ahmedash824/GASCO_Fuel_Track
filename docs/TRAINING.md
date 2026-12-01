# FuelTrack — Pilot Training Plan

The sessions are short, hands-on, and held on the pilot system using the UAT test vehicle. Never
use real fills for practice.

| Session | Audience | Length | Materials | Participants can… |
|---|---|---|---|---|
| D | Drivers (groups of 5–8) | 30 min | `DRIVER_GUIDE_AR.md` (printed, Arabic), their own pilot phone | sign in, record a fill with 2 photos, work offline, read their history, know who to call |
| S | Supervisors | 60 min | this page §S, `VALIDATION_AND_CONSUMPTION.md` | work the review queue, read each flag, correct with a reason, verify or reject |
| F | Fleet admin | 90 min | `IMPORT_GUIDE.md`, `PERMISSIONS.md`, `RUNBOOK.md` §7 | import and correct master data, reassign vehicles, manage users and phones, tune rules |
| M | Managers | 30 min | the consumption screen | read L/100 km, know why only verified full-to-full fills count |
| IT | GASCO IT | 2 h | `RUNBOOK.md`, `SECURITY_REVIEW.md` | install, back up, restore, update, roll back, respond to incidents |

## Session D: drivers (checklist for the trainer)

1. Install the app and sign in. Set a new password; explain that it is personal.
2. Record a practice fill:
   - receipt photo first, then the odometer;
   - the photos must be sharp, with the whole receipt in the frame.
3. Full tank vs. partial fill. Why it matters: consumption is measured between **full** fills.
4. Airplane mode demonstration: the fill waits on the phone and sends itself later. **Do not
   enter it twice.**
5. History: *waiting / sent / verified / rejected*. A rejected fill shows the supervisor's reason.
6. Lost phone, or a different vehicle than usual: call the supervisor. Never sign in for a
   colleague.

## Session S: supervisors

**Daily routine:** open *Transactions → needs review* once per shift.

1. **Look at the photos first,** then at the entered numbers.
2. For each flag, ask what would explain it. The most common causes:

   | Flag | Usual cause | Action |
   |---|---|---|
   | Odometer went backwards / big jump | Typing error | Correct the value from the photo, write the reason, verify |
   | Over tank capacity | Litres and amount swapped | Correct from the receipt |
   | Photo already used / similar photo | Same receipt submitted twice | Reject as duplicate |
   | Unusual consumption | Partial fill recorded as full, or a real issue | Check the fill type; if the data is right, verify and **raise it with the fleet manager** |

3. **Flags are questions, not accusations.** The system never takes disciplinary decisions;
   people do, after checking.
4. A correction always needs a reason. The audit trail shows who changed what.
5. You cannot verify a fill you entered yourself; another supervisor must do it.

## Session F: fleet admin

- Practice an import with the dry run, using the files in `docs/templates/examples`.
- Vehicle reassignment and its effect on drivers' phones.
- User lifecycle:
  - new driver → temporary password;
  - leaver → *inactive*;
  - lost phone → revoke the device.
- Validation rules: change one threshold, see the effect on the next fill, then change it back.
  Agree every change with the fleet manager.

## Session IT

Go through `RUNBOOK.md` together on the real VM:

- install;
- backup timer;
- **one full restore drill** (this is a go-live requirement);
- update and rollback;
- the security check;
- the incident table.

## After training

- Each driver submits one **practice fill** on the UAT vehicle, and the supervisor rejects it as
  "training".
- Record attendance in the table below.
- Week 1 of the pilot: the supervisor reviews the queue **daily**, and the project lead checks
  sync status and flags each morning.

| Session | Date | Trainer | Attendees |
|---|---|---|---|
| D | | | |
| S | | | |
| F | | | |
| M | | | |
| IT | | | |
